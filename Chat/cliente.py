import html
import json
import sys
from pathlib import Path

import asyncio
import grpc
import chat_pb2
import chat_pb2_grpc


from PySide6.QtGui import QColor 
from PySide6.QtCore import QModelIndex, QSize, Qt, QThread, Signal
from PySide6.QtGui import QIcon, QPixmap, QStandardItem, QStandardItemModel, QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QWidget,
)

from uis.conectar_ui import *
from uis.iniciarSesion_ui import *
from uis.principal_ui import *

BUFFER_SIZE = 1024
server = None
connected = False

BASE_DIR = Path(__file__).resolve().parent
IMAGES_DIR = BASE_DIR / "images"


class WorkerGrpc(QThread):
    finished_ok = Signal(object)
    finished_err = Signal(str)

    def __init__(self, fn, *args, parent=None, **kwargs):
        super().__init__(parent)
        self.fn = fn
        self.args = args
        self.kwargs = kwargs

    def run(self):
        try:
            resultado = self.fn(*self.args, **self.kwargs)
            self.finished_ok.emit(resultado)
        except Exception as exc:
            self.finished_err.emit(str(exc))


class ThreadGrpc(QThread):
    signal_evento = Signal(object)  # Emite objetos chat_pb2.EventoServidor
    signal_error = Signal(str)

    def __init__(self, host, port, user_id, name, parent=None):
        super().__init__(parent)
        self.target = f"{host}:{port}"
        self.user_id = str(user_id)
        self.name = name
        self.loop = None
        self.cola_salida = None
        self._stop_event = None
        self.conectado = False

    def enviar_evento(self, evento: chat_pb2.EventoCliente):
        """Seguro para llamarse desde el hilo principal de PySide6."""
        if self.loop and self.cola_salida:
            self.loop.call_soon_threadsafe(self.cola_salida.put_nowait, evento)

    def run(self):
        asyncio.run(self._ejecutar())

    async def _ejecutar(self):
        self.loop = asyncio.get_running_loop()
        self.cola_salida = asyncio.Queue()
        self._stop_event = asyncio.Event()

        async def generador_salida():
            while not self._stop_event.is_set():
                evento = await self.cola_salida.get()
                if evento is None:
                    break
                yield evento

        try:
            async with grpc.aio.insecure_channel(self.target) as canal:
                stub = chat_pb2_grpc.ChatServiceStub(canal)
                metadata = (
                    ("user-id", self.user_id),
                    ("user-name", self.name),
                )
                stream = stub.ConectarChat(generador_salida(), metadata=metadata)
                self.conectado = True
                async for evento in stream:
                    self.signal_evento.emit(evento)
        except Exception as e:
            if not self._stop_event.is_set():
                self.signal_error.emit(str(e))
        finally:
            self.conectado = False

    def stop(self):
        if self.loop and self._stop_event:
            self.loop.call_soon_threadsafe(self._stop_event.set)
            self.loop.call_soon_threadsafe(self.cola_salida.put_nowait, None)
        self.wait(2000)


class VentanaLogin(QWidget, Ui_Form):

    def __init__(self):
        super().__init__()
        self.setupUi(self)
        self.ventana_principal = None
        self._workers = []

        self.bton_login.clicked.connect(self.iniciar_sesion)
        self.bton_crear.clicked.connect(self.crear_cuenta)

    def _run_worker(self, fn, on_ok, on_err, *args, **kwargs):
        worker = WorkerGrpc(fn, *args, parent=self, **kwargs)
        self._workers.append(worker)

        def _cleanup():
            if worker in self._workers:
                self._workers.remove(worker)
            worker.deleteLater()

        worker.finished_ok.connect(on_ok)
        worker.finished_err.connect(on_err)
        worker.finished.connect(_cleanup)
        worker.start()

    def crear_cuenta(self):
        usuario = self.lineEdit.text().strip()
        contrasena = self.lineEdit_2.text().strip()
        host = self.lineEdit_3.text().strip()
        port = self.lineEdit_4.text().strip()

        if not all([usuario, contrasena, host, port]):
            QMessageBox.warning(
                self,
                "Campos vacíos",
                "Completa usuario, contraseña, IP y puerto para registrarte.",
            )
            return

        if not port.isdigit():
            QMessageBox.warning(
                self, "Puerto inválido", "El puerto debe ser un número."
            )
            return

        self.bton_crear.setEnabled(False)
        self.bton_login.setEnabled(False)

        def _llamar_registro():
            with grpc.insecure_channel(f"{host}:{port}") as canal:
                stub = chat_pb2_grpc.ChatServiceStub(canal)
                return stub.CrearCuenta(
                    chat_pb2.PeticionRegistro(
                        usuario=usuario,
                        contrasena=contrasena,
                        imagen_bytes=b"",
                    ),
                    timeout=5,
                )

        def _on_ok(respuesta):
            self.bton_crear.setEnabled(True)
            self.bton_login.setEnabled(True)
            if respuesta.exito:
                QMessageBox.information(
                    self,
                    "Cuenta creada",
                    f"El usuario '{usuario}' se registró correctamente.",
                )
            else:
                QMessageBox.warning(
                    self,
                    "Usuario existente",
                    respuesta.mensaje or "Ese nombre de usuario ya está registrado.",
                )

        def _on_err(err):
            self.bton_crear.setEnabled(True)
            self.bton_login.setEnabled(True)
            QMessageBox.critical(
                self,
                "Error de conexión",
                f"No se pudo conectar al servidor:\n{err}",
            )

        self._run_worker(_llamar_registro, _on_ok, _on_err)

    def iniciar_sesion(self):
        usuario = self.lineEdit.text().strip()
        contrasena = self.lineEdit_2.text().strip()
        host = self.lineEdit_3.text().strip()
        port = self.lineEdit_4.text().strip()

        if not all([usuario, contrasena, host, port]):
            QMessageBox.warning(
                self,
                "Campos vacíos",
                "Completa usuario, contraseña, IP y puerto.",
            )
            return

        if not port.isdigit():
            QMessageBox.warning(
                self, "Puerto inválido", "El puerto debe ser un número."
            )
            return

        self.bton_login.setEnabled(False)
        self.bton_crear.setEnabled(False)

        def _llamar_login():
            with grpc.insecure_channel(f"{host}:{port}") as canal:
                stub = chat_pb2_grpc.ChatServiceStub(canal)
                return stub.IniciarSesion(
                    chat_pb2.PeticionLogin(
                        usuario=usuario,
                        contrasena=contrasena,
                    ),
                    timeout=5,
                )

        def _on_ok(respuesta):
            self.bton_login.setEnabled(True)
            self.bton_crear.setEnabled(True)
            if not respuesta.exito:
                QMessageBox.warning(
                    self,
                    "Acceso denegado",
                    respuesta.mensaje or "Usuario o contraseña incorrectos.",
                )
                return

            self.ventana_principal = MainWindow(
                user_id=respuesta.id_usuario,
                user_name=respuesta.nombre_usuario,
                host=host,
                port=int(port),
            )
            self.ventana_principal.show()
            self.close()

        def _on_err(err):
            self.bton_login.setEnabled(True)
            self.bton_crear.setEnabled(True)
            QMessageBox.critical(
                self, "Error", f"Ocurrió un error al iniciar sesión:\n{err}"
            )

        self._run_worker(_llamar_login, _on_ok, _on_err)


class MainWindow(QMainWindow, Ui_Messenger):

    def __init__(
        self,
        user_id=None,
        user_name="",
        host=None,
        port=None,
        *args,
        **kwargs,
    ):
        QMainWindow.__init__(self, *args, **kwargs)
        self.setupUi(self)
        self.user_id = user_id
        self.user_name = user_name
        self.usuario_activo = "Global"
        self.grupo_activo_id = None
        self.canal_activo_id = None
        self.canal_creador_id = None
        self.categoria_actual = "chats"
        self.usuarios_conectados = []
        self.todos_usuarios_bd = []
        self.historial_global = []
        self.grupos_disponibles = []
        self.canales_disponibles = []
        self._workers = []
        self._cache_imagenes = {}

        self.actionSalir.triggered.connect(self.salir)
        self.coneccion = None
        self.btnSend.clicked.connect(self.mensaje_saliente)
        self.setWindowTitle("Messenger - Desconectado")
        self.txtSend.returnPressed.connect(self.mensaje_saliente)
        self.imagenes_usuarios = {}

        if hasattr(self, "listaChats"):
            self.listaChats.setIconSize(QSize(30, 30))

        # Pestañas superiores
        if hasattr(self, "btnChats"):
            self.btnChats.clicked.connect(lambda: self.cambiar_pestana("chats"))
        if hasattr(self, "btnGrupos"):
            self.btnGrupos.clicked.connect(lambda: self.cambiar_pestana("grupos"))
        if hasattr(self, "btnCanal"):
            self.btnCanal.clicked.connect(lambda: self.cambiar_pestana("canal"))

        # Botones del formulario de crear grupo
        if hasattr(self, "btnCrearGrupo"):
            self.btnCrearGrupo.clicked.connect(self.abrir_formulario_grupo)
        if hasattr(self, "btnCancelarGrupo"):
            self.btnCancelarGrupo.clicked.connect(self.cerrar_formulario_grupo)
        if hasattr(self, "btnGuardarGrupo"):
            self.btnGuardarGrupo.clicked.connect(self.confirmar_crear_grupo)

        # Botones del formulario de crear canal
        if hasattr(self, "btnCrearCanal"):
            self.btnCrearCanal.clicked.connect(self.abrir_formulario_canal)
        if hasattr(self, "btnCancelarCanal"):
            self.btnCancelarCanal.clicked.connect(self.cerrar_formulario_canal)
        if hasattr(self, "btnGuardarCanal"):
            self.btnGuardarCanal.clicked.connect(self.confirmar_crear_canal)

        self.modelo_chats = QStandardItemModel()
        self.listaChats.setModel(self.modelo_chats)
        self.listaChats.clicked.connect(self.user_seleccionado)

        if hasattr(self, "btnCerrarSesion"):
            self.btnCerrarSesion.clicked.connect(self.cerrar_sesion)

        if hasattr(self, "lblUserConectado"):
            etiqueta_user = (
                f"Usuario: {user_name}" if user_name else "Usuario: Desconectado"
            )
            self.lblUserConectado.setText(etiqueta_user)
        if hasattr(self, "lblIndicadorChat"):
            self.lblIndicadorChat.setText("Chat actual: Global")
        self.txtSend.setPlaceholderText("Mensaje en Global...")
        self.refrescar_lista_actual()

        if host and port and user_name:
            self.conectar_servidor(host, port, user_id, user_name)

    def _run_worker(self, fn, on_ok, on_err=None, *args, **kwargs):
        worker = WorkerGrpc(fn, *args, parent=self, **kwargs)
        self._workers.append(worker)

        def _cleanup():
            if worker in self._workers:
                self._workers.remove(worker)
            worker.deleteLater()

        worker.finished_ok.connect(on_ok)
        if on_err:
            worker.finished_err.connect(on_err)
        else:
            worker.finished_err.connect(lambda err: print(f"Error en hilo gRPC: {err}"))
        worker.finished.connect(_cleanup)
        worker.start()

    def _stub_call(self, fn):
        """Ejecuta una llamada Unary gRPC usando el host:port actual."""
        with grpc.insecure_channel(self.coneccion.target) as canal:
            stub = chat_pb2_grpc.ChatServiceStub(canal)
            return fn(stub)

    def _consultar_datos_iniciales(self, uid):
        if not self.coneccion:
            return [], [], []

        resp = self._stub_call(
            lambda stub: stub.ObtenerDatosIniciales(
                chat_pb2.PeticionDatosIniciales(
                    id_usuario=int(uid) if uid is not None else 0
                ),
                timeout=5,
            )
        )
        usuarios_info = [
            {
                "id_usuario": u.id_usuario,
                "nombre_usuario": u.nombre_usuario,
                "imagen": u.clave_imagen or None,
                "imagen_bytes": bytes(u.imagen_bytes) if u.imagen_bytes else None,
            }
            for u in resp.usuarios
        ]
        canales = [
            {
                "id_canal": c.id_canal,
                "nombre_canal": c.nombre_canal,
                "descripcion": c.descripcion,
                "id_creador": c.id_creador,
                "creador": c.creador,
                "imagen": c.imagen or None,
            }
            for c in resp.canales
        ]
        grupos = [
            {
                "id_grupo": g.id_grupo,
                "nombre_grupo": g.nombre_grupo,
                "imagen": g.imagen or None,
            }
            for g in resp.grupos
        ]
        return usuarios_info, canales, grupos

    def conectar_servidor(self, host, port, user_id, user_name):
        self.user_id = user_id
        self.user_name = user_name

        if self.coneccion:
            self.coneccion.stop()

        self.coneccion = ThreadGrpc(host, port, user_id, user_name, parent=self)
        self.coneccion.signal_evento.connect(self.procesar_evento)
        self.coneccion.signal_error.connect(
            lambda err: self.agregar_aviso_sistema(f"[Error gRPC: {err}]")
        )
        self.coneccion.start()

        # Se llama después de crear self.coneccion para que self.coneccion.target exista
        self.cargar_usuarios_bd()

        self.setWindowTitle(f"Messenger - Conectado ({user_name})")
        if hasattr(self, "lblUserConectado"):
            self.lblUserConectado.setText(f"Usuario: {user_name}")
        self.refrescar_lista_actual()

    def cargar_usuarios_bd(self):
        def _aplicar(resultado):
            usuarios_info, canales, grupos = resultado
            self.todos_usuarios_bd = [u["nombre_usuario"] for u in usuarios_info]
            self.imagenes_usuarios = {
                u["nombre_usuario"].strip().lower(): u.get("imagen_bytes") or u.get("imagen")
                for u in usuarios_info
                if u.get("nombre_usuario")
            }
            self.canales_disponibles = canales
            self.grupos_disponibles = grupos
            self._actualizar_avatar_usuario_actual()
            self.refrescar_lista_actual()

        self._run_worker(
            self._consultar_datos_iniciales,
            _aplicar,
            lambda err: print(f"Error al cargar datos por gRPC: {err}"),
            self.user_id,
        )

    def _obtener_pixmap_imagen(self, imagen_data) -> QPixmap | None:
        if not imagen_data:
            return None

        # Foto personalizada desde SQL Server (bytes)
        if isinstance(imagen_data, (bytes, bytearray, memoryview)):
            raw = bytes(imagen_data)
            clave_cache = hash(raw)
            if clave_cache in self._cache_imagenes:
                return self._cache_imagenes[clave_cache]

            pixmap = QPixmap()
            if pixmap.loadFromData(raw):
                self._cache_imagenes[clave_cache] = pixmap
                return pixmap
            return None

        # Foto aleatoria por defecto (nombre de archivo en images/)
        clave = str(imagen_data).strip()
        if clave in self._cache_imagenes:
            return self._cache_imagenes[clave]

        ruta = IMAGES_DIR / clave
        if not ruta.exists():
            return None

        pixmap = QPixmap(str(ruta))
        if pixmap.isNull():
            return None

        self._cache_imagenes[clave] = pixmap
        return pixmap

    def _pedir_historial_grpc(self, tipo: str, **kwargs):
        if not self.coneccion:
            return

        def _consultar():
            def _call(stub):
                if tipo == "privado":
                    return stub.ObtenerHistorialPrivado(
                        chat_pb2.PeticionHistorialPrivado(
                            usuario_actual=self.user_name,
                            usuario_objetivo=kwargs["usuario"],
                        )
                    )
                elif tipo == "grupo":
                    return stub.ObtenerHistorialGrupo(
                        chat_pb2.PeticionHistorialGrupo(
                            id_grupo=int(kwargs["id_grupo"]),
                            usuario_solicitante=self.user_name,
                        )
                    )
                elif tipo == "canal":
                    return stub.ObtenerHistorialCanal(
                        chat_pb2.PeticionHistorialCanal(
                            id_canal=int(kwargs["id_canal"]),
                        )
                    )

            return self._stub_call(_call)

        def _on_ok(respuesta):
            # Validar que el usuario siga en el mismo chat
            if tipo == "privado" and self.usuario_activo != kwargs["usuario"]:
                return
            if tipo == "grupo" and self.grupo_activo_id != kwargs["id_grupo"]:
                return
            if tipo == "canal" and self.canal_activo_id != kwargs["id_canal"]:
                return

            self.txtMsgs.clear()
            if not respuesta.mensajes:
                self.agregar_aviso_sistema("No hay mensajes previos en este chat.")
                return

            for m in respuesta.mensajes:
                es_mio = m.remitente.strip().lower() == self.user_name.strip().lower()
                self.agregar_burbuja(
                    m.remitente, m.contenido, es_mio=es_mio, fecha=m.fecha_envio
                )

        def _on_err(err):
            self.agregar_aviso_sistema(f"[Error al obtener historial: {err}]")

        self._run_worker(_consultar, _on_ok, _on_err)

    def _obtener_icono_imagen(self, clave_imagen) -> QIcon:
        pixmap = self._obtener_pixmap_imagen(clave_imagen)
        if not pixmap:
            return QIcon()
        return QIcon(pixmap)

    def _actualizar_avatar_chat(self, clave_imagen=None):
        if not hasattr(self, "lblAvatarChat"):
            return

        pixmap = self._obtener_pixmap_imagen(clave_imagen)
        if pixmap:
            escalado = pixmap.scaled(
                36,
                36,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.lblAvatarChat.setPixmap(escalado)
        else:
            self.lblAvatarChat.clear()

    def _actualizar_avatar_usuario_actual(self):
        if not hasattr(self, "lblAvatarUsuario"):
            return

        clave_img = None
        if self.user_name:
            clave_img = self.imagenes_usuarios.get(self.user_name.strip().lower())

        pixmap = self._obtener_pixmap_imagen(clave_img)
        if pixmap:
            escalado = pixmap.scaled(
                32,
                32,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.lblAvatarUsuario.setPixmap(escalado)
        else:
            self.lblAvatarUsuario.clear()

    def cambiar_pestana(self, pestana: str):
        self.categoria_actual = pestana
        botones = {
            "chats": getattr(self, "btnChats", None),
            "grupos": getattr(self, "btnGrupos", None),
            "canal": getattr(self, "btnCanal", None),
        }
        for clave, boton in botones.items():
            if boton is not None:
                boton.setProperty("active", "true" if clave == pestana else "false")
                boton.style().unpolish(boton)
                boton.style().polish(boton)

        if hasattr(self, "btnCrearGrupo"):
            self.btnCrearGrupo.setVisible(pestana == "grupos")

        if hasattr(self, "btnCrearCanal"):
            self.btnCrearCanal.setVisible(pestana == "canal")

        if hasattr(self, "stackedDerecha"):
            self.stackedDerecha.setCurrentIndex(0)

        self._actualizar_avatar_chat(None)

        if pestana != "grupos":
            self.grupo_activo_id = None

        if pestana != "canal":
            self.canal_activo_id = None
            self.canal_creador_id = None
            self._actualizar_permiso_envio_canal(True)

        if pestana == "grupos" and not self.grupo_activo_id:
            self.txtMsgs.clear()
            self.agregar_aviso_sistema(
                "Selecciona un grupo de la lista o haz clic en '+ Crear grupo'"
            )
            if hasattr(self, "lblIndicadorChat"):
                self.lblIndicadorChat.setText("Grupos")
        elif pestana == "canal" and not self.canal_activo_id:
            self.txtMsgs.clear()
            self.agregar_aviso_sistema(
                "Selecciona un canal de la lista o haz clic en '+ Crear canal'"
            )
            if hasattr(self, "lblIndicadorChat"):
                self.lblIndicadorChat.setText("Canales")

        self.refrescar_lista_actual()

    # ==================== FORMULARIO CREAR GRUPO ====================
    def abrir_formulario_grupo(self):
        self.txtNombreGrupo.clear()
        self.listaMiembrosGrupo.clear()

        unicos = {}
        for u in self.todos_usuarios_bd + self.usuarios_conectados:
            limpio = u.strip()
            if limpio and limpio.lower() != self.user_name.strip().lower():
                unicos[limpio.lower()] = limpio

        for nombre in sorted(unicos.values(), key=str.lower):
            item = QListWidgetItem(nombre)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.listaMiembrosGrupo.addItem(item)

        self.lblIndicadorChat.setText("Nuevo grupo")
        self.stackedDerecha.setCurrentIndex(1)
        self.txtNombreGrupo.setFocus()

    def cerrar_formulario_grupo(self):
        self.stackedDerecha.setCurrentIndex(0)
        self.actualizar_indicador_chat()

    def _crear_grupo_y_consultar(self, nombre_grupo, uid, miembros):
        resp = self._stub_call(
            lambda stub: stub.CrearGrupo(
                chat_pb2.PeticionCrearGrupo(
                    nombre_grupo=nombre_grupo,
                    id_creador=int(uid),
                    miembros=miembros,
                ),
                timeout=5,
            )
        )
        if not resp.exito:
            return None, []

        grupos = [
            {
                "id_grupo": g.id_grupo,
                "nombre_grupo": g.nombre_grupo,
                "imagen": g.imagen or None,
            }
            for g in resp.grupos
        ]
        return resp.id_grupo, grupos

    def confirmar_crear_grupo(self):
        nombre_grupo = self.txtNombreGrupo.text().strip()
        if not nombre_grupo:
            QMessageBox.warning(
                self, "Falta nombre", "Escribe un nombre para el grupo."
            )
            return

        miembros = []
        for i in range(self.listaMiembrosGrupo.count()):
            item = self.listaMiembrosGrupo.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                miembros.append(item.text().strip())

        if not miembros:
            QMessageBox.warning(
                self, "Sin miembros", "Selecciona al menos un miembro para el grupo."
            )
            return

        self.btnGuardarGrupo.setEnabled(False)

        def _on_ok(resultado):
            self.btnGuardarGrupo.setEnabled(True)
            id_grupo, grupos = resultado
            if not id_grupo:
                QMessageBox.critical(
                    self, "Error", "No se pudo guardar el grupo en la base de datos."
                )
                return

            self.grupos_disponibles = grupos
            grupo_creado = next(
                (g for g in self.grupos_disponibles if int(g["id_grupo"]) == int(id_grupo)),
                None,
            )
            clave_img_grupo = grupo_creado.get("imagen") if grupo_creado else None

            if self.coneccion and self.coneccion.conectado:
                self.coneccion.enviar_evento(
                    chat_pb2.EventoCliente(
                        nuevo_grupo=chat_pb2.NotificacionNuevoGrupo(
                            id_grupo=int(id_grupo),
                            nombre_grupo=nombre_grupo,
                            miembros=miembros,
                            clave_imagen=clave_img_grupo or "",
                        )
                    )
                )

            self.refrescar_lista_actual()
            self.grupo_activo_id = id_grupo
            self.canal_activo_id = None
            self.canal_creador_id = None
            self.usuario_activo = nombre_grupo

            self._actualizar_permiso_envio_canal(True)
            self._actualizar_avatar_chat(clave_img_grupo)
            self.actualizar_indicador_chat()

            self.cerrar_formulario_grupo()
            self.txtSend.setPlaceholderText(f"Mensaje en {nombre_grupo}...")
            self.txtMsgs.clear()
            self.agregar_aviso_sistema(
                f"Grupo '{nombre_grupo}' creado. Miembros: {', '.join(miembros)}"
            )

        def _on_err(err):
            self.btnGuardarGrupo.setEnabled(True)
            QMessageBox.critical(self, "Error", f"No se pudo crear el grupo:\n{err}")

        self._run_worker(
            self._crear_grupo_y_consultar,
            _on_ok,
            _on_err,
            nombre_grupo,
            self.user_id,
            miembros,
        )

    # ==================== LISTAS Y RENDERIZADO ====================
    def refrescar_lista_actual(self):
        if self.categoria_actual == "chats":
            unicos = {}
            for u in self.todos_usuarios_bd + self.usuarios_conectados:
                limpio = u.strip()
                if limpio:
                    unicos[limpio.lower()] = limpio

            mi_usuario = self.user_name.strip()
            if mi_usuario:
                unicos[mi_usuario.lower()] = mi_usuario

            lista_usuarios = list(unicos.values())
            conectados_lower = {u.lower() for u in self.usuarios_conectados}
            mi_usuario_lower = mi_usuario.lower()

            lista_usuarios.sort(
                key=lambda u: (
                    u.lower() != mi_usuario_lower,
                    u.lower() not in conectados_lower,
                    u.lower(),
                )
            )
            self.actualizar_usuarios(["Global"] + lista_usuarios, es_chat=True)
        elif self.categoria_actual == "grupos":
            self.actualizar_usuarios(
                self.grupos_disponibles, es_chat=False, es_grupo=True
            )
        elif self.categoria_actual == "canal":
            self.actualizar_usuarios(self.canales_disponibles, es_chat=False)

    def actualizar_usuarios(
        self, usuarios: list, es_chat: bool = False, es_grupo: bool = False
    ):
        self.modelo_chats.clear()
        conectados_lower = {u.lower() for u in self.usuarios_conectados}
        mi_usuario_lower = self.user_name.strip().lower()

        for usuario in usuarios:
            if isinstance(usuario, dict):
                if es_grupo and "nombre_grupo" in usuario:
                    nombre_g = str(usuario["nombre_grupo"]).strip()
                    if not nombre_g:
                        continue
                    item = QStandardItem(f"[G] {nombre_g}")
                    item.setIcon(self._obtener_icono_imagen(usuario.get("imagen")))
                    item.setEditable(False)
                    item.setData(usuario, Qt.ItemDataRole.UserRole)
                    self.modelo_chats.appendRow(item)
                elif "nombre_canal" in usuario:
                    nombre_c = str(usuario["nombre_canal"]).strip()
                    if not nombre_c:
                        continue
                    item = QStandardItem(f"# {nombre_c}")
                    item.setIcon(self._obtener_icono_imagen(usuario.get("imagen")))
                    item.setEditable(False)
                    item.setData(usuario, Qt.ItemDataRole.UserRole)
                    self.modelo_chats.appendRow(item)
                continue

            usuario_str = str(usuario).strip()
            if not usuario_str:
                continue

            color_texto = None
            if es_chat:
                if usuario_str == "Global":
                    texto_visible = "@ Global"
                elif usuario_str.lower() == mi_usuario_lower:
                    en_linea = connected or usuario_str.lower() in conectados_lower
                    simbolo = "●" if en_linea else "○"
                    color_texto = QColor("#22c55e") if en_linea else QColor("#a1a1aa")
                    texto_visible = f"{simbolo} {usuario_str} (tú)"
                elif usuario_str.lower() in conectados_lower:
                    color_texto = QColor("#22c55e")
                    texto_visible = f"● {usuario_str}"
                else:
                    color_texto = QColor("#a1a1aa")
                    texto_visible = f"○ {usuario_str}"
            else:
                texto_visible = usuario_str

            item = QStandardItem(texto_visible)
            item.setEditable(False)
            item.setData(usuario_str, Qt.ItemDataRole.UserRole)
            if color_texto:
                item.setForeground(color_texto)

            if es_chat and usuario_str != "Global":
                clave_img = self.imagenes_usuarios.get(usuario_str.lower())
                if clave_img:
                    item.setIcon(self._obtener_icono_imagen(clave_img))

            self.modelo_chats.appendRow(item)

    def actualizar_indicador_chat(self):
        if not hasattr(self, "lblIndicadorChat"):
            return
        usuario = getattr(self, "usuario_activo", "Global")
        if self.categoria_actual == "grupos":
            if getattr(self, "grupo_activo_id", None):
                self.lblIndicadorChat.setText(f"Grupo: {usuario}")
            else:
                self.lblIndicadorChat.setText("Grupos")
        elif usuario == "Global":
            self.lblIndicadorChat.setText("Chat actual: Global")
        elif self.categoria_actual == "chats":
            conectados_lower = {u.lower() for u in self.usuarios_conectados}
            es_yo = usuario.lower() == self.user_name.strip().lower()
            etiqueta = f"{usuario} (tú)" if es_yo else usuario
            estado = (
                "🟢 En línea"
                if (es_yo and connected) or (usuario.lower() in conectados_lower)
                else "⚪ Desconectado"
            )
            self.lblIndicadorChat.setText(f"Chat actual: {etiqueta} · {estado}")
        elif self.categoria_actual == "canal":
            self.lblIndicadorChat.setText(f"Canal: {usuario}")

    # ==================== SELECCIÓN, ENVÍO Y RECEPCIÓN ====================
    def user_seleccionado(self, index: QModelIndex):
        data = index.data(Qt.ItemDataRole.UserRole) or index.data()
        if not data:
            return

        if hasattr(self, "stackedDerecha"):
            self.stackedDerecha.setCurrentIndex(0)

        # ==================== 1. GRUPOS ====================
        if self.categoria_actual == "grupos" and isinstance(data, dict):
            self.grupo_activo_id = data["id_grupo"]
            self.canal_activo_id = None
            self.canal_creador_id = None
            self.usuario_activo = data["nombre_grupo"]

            self._actualizar_permiso_envio_canal(True)
            self._actualizar_avatar_chat(data.get("imagen"))
            self.actualizar_indicador_chat()

            self.txtSend.setPlaceholderText(f"Mensaje en {self.usuario_activo}...")
            self.txtSend.setFocus()
            self.txtMsgs.clear()

            if self.coneccion and self.coneccion.conectado:
                self._pedir_historial_grpc("grupo", id_grupo=self.grupo_activo_id)
            return

        # ==================== 2. CANALES ====================
        if self.categoria_actual == "canal" and isinstance(data, dict):
            self.grupo_activo_id = None
            self.canal_activo_id = data["id_canal"]
            self.canal_creador_id = data.get("id_creador")
            self.usuario_activo = data["nombre_canal"]

            es_creador = (
                self.canal_creador_id is not None
                and str(self.canal_creador_id) == str(self.user_id)
            )
            self._actualizar_permiso_envio_canal(es_creador)
            self._actualizar_avatar_chat(data.get("imagen"))
            self.actualizar_indicador_chat()

            self.txtSend.setPlaceholderText(f"Mensaje en #{self.usuario_activo}...")
            if es_creador:
                self.txtSend.setFocus()
            self.txtMsgs.clear()

            if self.coneccion and self.coneccion.conectado:
                self._pedir_historial_grpc("canal", id_canal=self.canal_activo_id)
            return

        # ==================== 3. GLOBAL Y CHAT PRIVADO ====================
        self.grupo_activo_id = None
        self.canal_activo_id = None
        self.canal_creador_id = None
        usuario = str(data).strip()
        self.usuario_activo = usuario

        self._actualizar_permiso_envio_canal(True)
        if usuario == "Global":
            self._actualizar_avatar_chat(None)
        else:
            self._actualizar_avatar_chat(self.imagenes_usuarios.get(usuario.lower()))

        self.actualizar_indicador_chat()
        self.txtSend.setPlaceholderText(f"Mensaje en {usuario}...")
        self.txtSend.setFocus()

        if usuario == "Global":
            self.mostrar_global()
        elif self.categoria_actual == "chats" and self.coneccion and self.coneccion.conectado:
            self.txtMsgs.clear()
            self._pedir_historial_grpc("privado", usuario=usuario)
        else:
            self.txtMsgs.clear()
            self.agregar_aviso_sistema(f"Estás en {usuario}")

    def mensaje_saliente(self):
        texto = self.txtSend.text().strip()
        destino = getattr(self, "usuario_activo", None) or "Global"
        if not texto or not self.coneccion or not self.coneccion.conectado:
            return

        if self.categoria_actual == "grupos":
            if not self.grupo_activo_id:
                self.agregar_aviso_sistema(
                    "Selecciona o crea un grupo antes de enviar un mensaje."
                )
                return
            self.coneccion.enviar_evento(
                chat_pb2.EventoCliente(
                    mensaje_grupo=chat_pb2.MensajeGrupo(
                        id_grupo=int(self.grupo_activo_id),
                        remitente=self.user_name,
                        contenido=texto,
                    )
                )
            )

        elif self.categoria_actual == "canal":
            if not self.canal_activo_id:
                self.agregar_aviso_sistema(
                    "Selecciona o crea un canal antes de enviar un mensaje."
                )
                return
            if self.canal_creador_id is not None and str(self.canal_creador_id) != str(
                self.user_id
            ):
                self.agregar_aviso_sistema(
                    "Solo el creador puede enviar mensajes en este canal."
                )
                return
            self.coneccion.enviar_evento(
                chat_pb2.EventoCliente(
                    mensaje_canal=chat_pb2.MensajeCanal(
                        id_canal=int(self.canal_activo_id),
                        remitente=self.user_name,
                        contenido=texto,
                    )
                )
            )

        elif destino == "Global":
            self.coneccion.enviar_evento(
                chat_pb2.EventoCliente(
                    mensaje_global=chat_pb2.MensajeGlobal(
                        remitente=self.user_name,
                        contenido=texto,
                    )
                )
            )
            self.historial_global.append(("burbuja", "Tú", texto, True))

        else:
            self.coneccion.enviar_evento(
                chat_pb2.EventoCliente(
                    mensaje_privado=chat_pb2.MensajePrivado(
                        remitente=self.user_name,
                        destinatario=destino,
                        contenido=texto,
                    )
                )
            )

        self.txtSend.clear()
        self.agregar_burbuja("Tú", texto, es_mio=True)

    def _aplicar_usuarios_bd(self, usuarios_info):
        if usuarios_info:
            self.imagenes_usuarios = {
                u["nombre_usuario"].strip().lower(): u.get("imagen_bytes") or u.get("imagen")
                for u in usuarios_info
                if u.get("nombre_usuario")
            }
            bd_lower = {u.lower() for u in self.todos_usuarios_bd}
            for u in usuarios_info:
                nombre_bd = u["nombre_usuario"]
                if nombre_bd.lower() not in bd_lower:
                    self.todos_usuarios_bd.append(nombre_bd)
                    bd_lower.add(nombre_bd.lower())

        bd_lower = {u.lower() for u in self.todos_usuarios_bd}
        for u in self.usuarios_conectados:
            if u.lower() not in bd_lower:
                self.todos_usuarios_bd.append(u)
                bd_lower.add(u.lower())

        self._actualizar_avatar_usuario_actual()
        self.refrescar_lista_actual()
        self.actualizar_indicador_chat()

    def procesar_evento(self, evento: chat_pb2.EventoServidor):
        tipo = evento.WhichOneof("tipo")

        if tipo == "lista_usuarios":
            self.usuarios_conectados = list(evento.lista_usuarios.usuarios)
            self.refrescar_lista_actual()
            self.actualizar_indicador_chat()

            def _pedir_usuarios():
                resp = self._stub_call(
                    lambda stub: stub.ObtenerUsuarios(chat_pb2.Vacio(), timeout=5)
                )
                return [
                    {
                        "id_usuario": u.id_usuario,
                        "nombre_usuario": u.nombre_usuario,
                        "imagen": u.clave_imagen or None,
                        "imagen_bytes": bytes(u.imagen_bytes) if u.imagen_bytes else None,
                    }
                    for u in resp.usuarios
                ]

            self._run_worker(_pedir_usuarios, self._aplicar_usuarios_bd)

        elif tipo == "sesion_duplicada" and evento.sesion_duplicada:
            if self.coneccion:
                self.coneccion.stop()
            QMessageBox.warning(
                self,
                "Sesión duplicada",
                f"El usuario '{self.user_name}' ya tiene una sesión activa.",
            )
            self.ventana_login = VentanaLogin()
            self.ventana_login.show()
            self.close()

        elif tipo == "mensaje_global":
            m = evento.mensaje_global
            self.historial_global.append(("burbuja", m.remitente, m.contenido, False))
            if self.usuario_activo == "Global":
                self.agregar_burbuja(m.remitente, m.contenido, es_mio=False)

        elif tipo == "mensaje_privado":
            m = evento.mensaje_privado
            if m.remitente.strip().lower() == self.user_name.strip().lower():
                return
            if (self.usuario_activo or "").lower() == m.remitente.strip().lower():
                self.agregar_burbuja(m.remitente, m.contenido, es_mio=False)
            else:
                self.agregar_aviso_sistema(f"Nuevo mensaje privado de {m.remitente}")

        elif tipo == "mensaje_grupo":
            m = evento.mensaje_grupo
            if m.remitente.strip().lower() == self.user_name.strip().lower():
                return
            if self.categoria_actual == "grupos" and self.grupo_activo_id == m.id_grupo:
                self.agregar_burbuja(m.remitente, m.contenido, es_mio=False)
            else:
                self.agregar_aviso_sistema(f"Nuevo mensaje de grupo de {m.remitente}")

        elif tipo == "mensaje_canal":
            m = evento.mensaje_canal
            if m.remitente.strip().lower() == self.user_name.strip().lower():
                return
            if self.categoria_actual == "canal" and self.canal_activo_id == m.id_canal:
                self.agregar_burbuja(m.remitente, m.contenido, es_mio=False)
            else:
                self.agregar_aviso_sistema(f"Nuevo mensaje en canal de {m.remitente}")

        elif tipo == "nuevo_grupo":
            if self.user_id is not None:

                def _pedir_grupos():
                    resp = self._stub_call(
                        lambda stub: stub.ObtenerGruposUsuario(
                            chat_pb2.PeticionUsuarioId(id_usuario=int(self.user_id)),
                            timeout=5,
                        )
                    )
                    return [
                        {
                            "id_grupo": g.id_grupo,
                            "nombre_grupo": g.nombre_grupo,
                            "imagen": g.imagen or None,
                        }
                        for g in resp.grupos
                    ]

                def _on_grupos(grupos):
                    self.grupos_disponibles = grupos
                    if self.categoria_actual == "grupos":
                        self.refrescar_lista_actual()

                self._run_worker(_pedir_grupos, _on_grupos)

        elif tipo == "nuevo_canal":
            nc = evento.nuevo_canal
            canal_dict = {
                "id_canal": nc.id_canal,
                "nombre_canal": nc.nombre_canal,
                "descripcion": nc.descripcion,
                "id_creador": nc.id_creador,
                "creador": "",
                "imagen": nc.clave_imagen or None,
            }
            if (
                self._agregar_canal_local(canal_dict)
                and self.categoria_actual == "canal"
            ):
                self.refrescar_lista_actual()

        elif tipo == "aviso":
            self.agregar_aviso_sistema(evento.aviso.texto)

    def mostrar_historial_canal(self, raw_data: str):
        try:
            data = json.loads(raw_data.strip())
        except json.JSONDecodeError:
            self.agregar_aviso_sistema("Error al obtener historial del canal")
            return

        id_canal = data.get("id_canal")
        mensajes = data.get("mensajes", [])

        if getattr(self, "canal_activo_id", None) != id_canal:
            return

        self.txtMsgs.clear()

        if not mensajes:
            self.agregar_aviso_sistema("No hay mensajes previos en este canal")
            return

        for msg in mensajes:
            remitente = msg.get("remitente", "Desconocido")
            contenido = msg.get("contenido", "")
            fecha = msg.get("fecha_envio", "")
            es_mio = remitente.strip().lower() == self.user_name.strip().lower()
            self.agregar_burbuja(remitente, contenido, es_mio=es_mio, fecha=fecha)

    def mostrar_historial_grupo(self, raw_data: str):
        try:
            data = json.loads(raw_data.strip())
        except json.JSONDecodeError:
            self.agregar_aviso_sistema("Error al obtener historial del grupo")
            return

        id_grupo = data.get("id_grupo")
        mensajes = data.get("mensajes", [])

        if getattr(self, "grupo_activo_id", None) != id_grupo:
            return

        self.txtMsgs.clear()

        if not mensajes:
            self.agregar_aviso_sistema("No hay mensajes previos en este grupo")
            return

        for msg in mensajes:
            remitente = msg.get("remitente", "Desconocido")
            contenido = msg.get("contenido", "")
            fecha = msg.get("fecha_envio", "")
            es_mio = remitente.strip().lower() == self.user_name.strip().lower()
            self.agregar_burbuja(remitente, contenido, es_mio=es_mio, fecha=fecha)

    def mostrar_historial(self, raw_data: str):
        try:
            data = json.loads(raw_data.strip())
        except json.JSONDecodeError:
            self.agregar_aviso_sistema("Error al obtener historial")
            return

        con_usuario = data.get("con_usuario")
        mensajes = data.get("mensajes", [])

        if getattr(self, "usuario_activo", None) and con_usuario != self.usuario_activo:
            return

        self.txtMsgs.clear()

        if not mensajes:
            self.agregar_aviso_sistema(f"No hay mensajes previos con {con_usuario}")
            return

        for msg in mensajes:
            remitente = msg.get("remitente", "Desconocido")
            contenido = msg.get("contenido", "")
            fecha = msg.get("fecha_envio", "")
            es_mio = remitente.strip().lower() == self.user_name.strip().lower()
            self.agregar_burbuja(remitente, contenido, es_mio=es_mio, fecha=fecha)

    def mostrar_global(self):
        self.txtMsgs.clear()
        if not self.historial_global:
            self.agregar_aviso_sistema("Estás en el chat Global")
            return

        for item in self.historial_global:
            if item[0] == "burbuja":
                _, remitente, contenido, es_mio = item
                self.agregar_burbuja(remitente, contenido, es_mio=es_mio)
            elif item[0] == "sistema":
                _, texto = item
                self.agregar_aviso_sistema(texto)

    def agregar_burbuja(self, remitente: str, texto: str, es_mio: bool, fecha: str = ""):
        if not hasattr(self.txtMsgs, "insertHtml"):
            prefijo = "Tú" if es_mio else remitente
            self.mensage_entrante(f"<{prefijo}> {texto}\n")
            return

        texto_seguro = html.escape(texto).replace("\n", "<br>")
        remitente_seguro = html.escape("Tú" if es_mio else remitente)
        fecha_html = (
            f" <span style='color:#71717a; font-size:10px;'>({html.escape(fecha)})</span>"
            if fecha
            else ""
        )

        if es_mio:
            bloque_html = f"""
            <table width="100%" border="0" cellspacing="0" cellpadding="2">
                <tr>
                    <td width="25%"></td>
                    <td width="75%" align="right">
                        <div style="color: #93c5fd; font-size: 11px; font-weight: bold; margin-bottom: 2px;">
                            {remitente_seguro}{fecha_html}
                        </div>
                        <table border="0" cellspacing="0" cellpadding="8" style="background-color: #2563eb; border-radius: 10px;">
                            <tr>
                                <td style="color: #ffffff; font-size: 13px; text-align: left;">
                                    {texto_seguro}
                                </td>
                            </tr>
                        </table>
                    </td>
                </tr>
            </table>
            """
        else:
            bloque_html = f"""
            <table width="100%" border="0" cellspacing="0" cellpadding="2">
                <tr>
                    <td width="75%" align="left">
                        <div style="color: #a1a1aa; font-size: 11px; font-weight: bold; margin-bottom: 2px;">
                            {remitente_seguro}{fecha_html}
                        </div>
                        <table border="0" cellspacing="0" cellpadding="8" style="background-color: #27272a; border-radius: 10px;">
                            <tr>
                                <td style="color: #f4f4f5; font-size: 13px; text-align: left;">
                                    {texto_seguro}
                                </td>
                            </tr>
                        </table>
                    </td>
                    <td width="25%"></td>
                </tr>
            </table>
            """

        cursor = self.txtMsgs.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertHtml(bloque_html)
        self.txtMsgs.setTextCursor(cursor)
        self.txtMsgs.verticalScrollBar().setValue(
            self.txtMsgs.verticalScrollBar().maximum()
        )

    def agregar_aviso_sistema(self, texto: str):
        if not hasattr(self.txtMsgs, "insertHtml"):
            self.mensage_entrante(texto + "\n")
            return

        texto_seguro = html.escape(texto)
        bloque_html = f"""
        <table width="100%" border="0" cellspacing="0" cellpadding="4">
            <tr>
                <td align="center" style="color: #71717a; font-size: 11px; font-style: italic;">
                    {texto_seguro}
                </td>
            </tr>
        </table>
        """
        cursor = self.txtMsgs.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertHtml(bloque_html)
        self.txtMsgs.setTextCursor(cursor)
        self.txtMsgs.verticalScrollBar().setValue(
            self.txtMsgs.verticalScrollBar().maximum()
        )

    def mensage_entrante(self, mensaje):
        if hasattr(self.txtMsgs, "setPlainText"):
            self.txtMsgs.setPlainText(self.txtMsgs.toPlainText() + mensaje)
        else:
            self.txtMsgs.append(mensaje)
        self.txtMsgs.verticalScrollBar().setValue(
            self.txtMsgs.verticalScrollBar().maximum()
        )

    def _detener_hilos(self):
        if self.coneccion:
            self.coneccion.stop()
            self.coneccion = None
        for worker in list(self._workers):
            worker.wait(2000)

    def closeEvent(self, event):
        self._detener_hilos()
        super().closeEvent(event)

    def salir(self):
        self._detener_hilos()
        sys.exit()

    def showDialog(self):
        dialog = MiDialogo(self)
        resp = dialog.exec()
        if resp == 1:
            host = dialog.txtServer.text().strip()
            user = dialog.txtUser.text().strip() or self.user_name
            port = dialog.txtPort.text().strip()
            if host and port and port.isnumeric():
                self.conectar_servidor(host, int(port), self.user_id, user)

    def abrir_formulario_canal(self):
        self.txtNombreCanal.clear()
        self.txtDescripcionCanal.clear()
        self.lblIndicadorChat.setText("Nuevo canal")
        self.stackedDerecha.setCurrentWidget(self.pageCrearCanal)
        self.txtNombreCanal.setFocus()

    def cerrar_formulario_canal(self):
        self.txtNombreCanal.clear()
        self.txtDescripcionCanal.clear()
        self.stackedDerecha.setCurrentWidget(self.pageChat)
        self.actualizar_indicador_chat()

    def _agregar_canal_local(self, canal: dict) -> bool:
        nombre = str(canal.get("nombre_canal", "")).strip()
        id_canal = canal.get("id_canal")
        if not nombre:
            return False

        for c in self.canales_disponibles:
            if isinstance(c, dict):
                if (id_canal is not None and c.get("id_canal") == id_canal) or (
                    c.get("nombre_canal", "").strip().lower() == nombre.lower()
                ):
                    return False
            elif str(c).strip().lower() == nombre.lower():
                return False

        self.canales_disponibles.append(
            {
                "id_canal": id_canal,
                "nombre_canal": nombre,
                "descripcion": str(canal.get("descripcion", "")).strip(),
                "id_creador": canal.get("id_creador"),
                "creador": str(canal.get("creador", "")).strip(),
                "imagen": canal.get("imagen"),
            }
        )
        self.canales_disponibles.sort(
            key=lambda x: (
                x["nombre_canal"].lower() if isinstance(x, dict) else str(x).lower()
            )
        )
        return True

    def _crear_canal_y_consultar(self, nombre_canal, descripcion_canal, uid):
        resp = self._stub_call(
            lambda stub: stub.CrearCanal(
                chat_pb2.PeticionCrearCanal(
                    nombre_canal=nombre_canal,
                    descripcion=descripcion_canal,
                    id_creador=int(uid),
                ),
                timeout=5,
            )
        )
        if not resp.exito:
            return None, None
        return resp.id_canal, (resp.clave_imagen or None)

    def confirmar_crear_canal(self):
        nombre_canal = self.txtNombreCanal.text().strip()
        descripcion_canal = self.txtDescripcionCanal.text().strip()

        if not nombre_canal:
            QMessageBox.warning(
                self, "Falta nombre", "Escribe un nombre para el canal."
            )
            return

        if self.user_id is None:
            QMessageBox.warning(
                self,
                "Sesión no válida",
                "No se detectó tu usuario para crear el canal.",
            )
            return

        self.btnGuardarCanal.setEnabled(False)

        def _on_ok(resultado):
            self.btnGuardarCanal.setEnabled(True)
            id_canal, clave_img = resultado
            if not id_canal:
                QMessageBox.critical(
                    self,
                    "Error al crear canal",
                    "No se pudo guardar el canal (puede que ya exista o haya error en BD).",
                )
                return

            nuevo_canal = {
                "id_canal": id_canal,
                "nombre_canal": nombre_canal,
                "descripcion": descripcion_canal,
                "id_creador": self.user_id,
                "creador": self.user_name,
                "imagen": clave_img,
            }

            self._agregar_canal_local(nuevo_canal)
            if self.categoria_actual == "canal":
                self.refrescar_lista_actual()

            if self.coneccion and self.coneccion.conectado:
                self.coneccion.enviar_evento(
                    chat_pb2.EventoCliente(
                        nuevo_canal=chat_pb2.NotificacionNuevoCanal(
                            id_canal=int(id_canal),
                            nombre_canal=nombre_canal,
                            descripcion=descripcion_canal,
                            id_creador=int(self.user_id),
                            clave_imagen=clave_img or "",
                        )
                    )
                )
            self.grupo_activo_id = None
            self.canal_activo_id = id_canal
            self.canal_creador_id = self.user_id
            self.usuario_activo = nombre_canal

            self._actualizar_permiso_envio_canal(True)
            self._actualizar_avatar_chat(clave_img)
            self.actualizar_indicador_chat()

            self.cerrar_formulario_canal()
            self.txtSend.setPlaceholderText(f"Mensaje en #{nombre_canal}...")
            self.txtMsgs.clear()

            aviso = f"Canal '{nombre_canal}' creado."
            if descripcion_canal:
                aviso += f" Descripción: {descripcion_canal}"
            self.agregar_aviso_sistema(aviso)

        def _on_err(err):
            self.btnGuardarCanal.setEnabled(True)
            QMessageBox.critical(
                self, "Error al crear canal", f"Ocurrió un error al crear el canal:\n{err}"
            )

        self._run_worker(
            self._crear_canal_y_consultar,
            _on_ok,
            _on_err,
            nombre_canal,
            descripcion_canal,
            self.user_id,
        )

    def _actualizar_permiso_envio_canal(self, puede_escribir: bool = True):
        if hasattr(self, "lblSoloCreadorCanal"):
            self.lblSoloCreadorCanal.setVisible(not puede_escribir)
        if hasattr(self, "txtSend"):
            self.txtSend.setVisible(puede_escribir)
            self.txtSend.setEnabled(puede_escribir)
            if not puede_escribir:
                self.txtSend.clear()
        if hasattr(self, "btnSend"):
            self.btnSend.setVisible(puede_escribir)
            self.btnSend.setEnabled(puede_escribir)

    def cerrar_sesion(self):
        respuesta = QMessageBox.question(
            self,
            "Cerrar sesión",
            "¿Seguro que quieres cerrar tu sesión actual?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if respuesta != QMessageBox.StandardButton.Yes:
            return

        self._detener_hilos()
        self.ventana_login = VentanaLogin()
        self.ventana_login.show()
        self.close()


class MiDialogo(QDialog, Ui_Dialog):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setupUi(self)