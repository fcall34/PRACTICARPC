import sys
import grpc
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QWidget

import chat_pb2
import chat_pb2_grpc
from cliente import MainWindow
from uis.iniciarSesion_ui import Ui_Form


class VentanaLogin(QWidget, Ui_Form):

    def __init__(self):
        super().__init__()
        self.setupUi(self)
        self.ventana_principal = None

        self.bton_login.clicked.connect(self.iniciar_sesion)
        self.bton_crear.clicked.connect(self.crear_cuenta)

    def _pedir_foto_perfil(self) -> bytes | None:
        respuesta = QMessageBox.question(
            self,
            "Foto de perfil",
            "¿Deseas subir una foto de perfil?\n(Si eliges 'No', se te asignará una aleatoria.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if respuesta != QMessageBox.StandardButton.Yes:
            return None

        ruta, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar foto de perfil",
            "",
            "Imágenes (*.png *.jpg *.jpeg *.webp)",
        )
        if not ruta:
            return None

        pixmap = QPixmap(ruta)
        if pixmap.isNull():
            QMessageBox.warning(
                self, "Imagen inválida", "No se pudo leer la imagen. Se usará una aleatoria."
            )
            return None

        escalado = pixmap.scaled(
            128,
            128,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        ba = QByteArray()
        buffer = QBuffer(ba)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        escalado.save(buffer, "PNG")
        return bytes(ba)

    def _obtener_stub(self, ip: str, puerto: str):
        canal = grpc.insecure_channel(f"{ip}:{puerto}")
        stub = chat_pb2_grpc.ChatServiceStub(canal)
        return canal, stub

    def crear_cuenta(self):
        usuario = self.lineEdit.text().strip()
        contrasena = self.lineEdit_2.text().strip()
        ip = self.lineEdit_3.text().strip()
        puerto = self.lineEdit_4.text().strip()

        if not all([usuario, contrasena, ip, puerto]):
            QMessageBox.warning(
                self,
                "Datos incompletos",
                "Llena usuario, contraseña, IP y puerto para registrarte.",
            )
            return

        if not puerto.isdigit():
            QMessageBox.warning(
                self, "Puerto inválido", "El puerto debe ser un número."
            )
            return

        imagen_bytes = self._pedir_foto_perfil()

        try:
            with grpc.insecure_channel(f"{ip}:{puerto}") as canal:
                stub = chat_pb2_grpc.ChatServiceStub(canal)
                peticion = chat_pb2.PeticionRegistro(
                    usuario=usuario,
                    contrasena=contrasena,
                    imagen_bytes=imagen_bytes or b"",
                )
                respuesta = stub.CrearCuenta(peticion, timeout=5)

            if respuesta.exito:
                QMessageBox.information(
                    self, "Registro exitoso", f"Usuario '{usuario}' creado."
                )
            else:
                QMessageBox.warning(
                    self,
                    "No se pudo registrar",
                    respuesta.mensaje or "Ese nombre de usuario ya existe.",
                )
        except grpc.RpcError as e:
            QMessageBox.critical(
                self,
                "Error de conexión",
                f"No se pudo conectar al servidor {ip}:{puerto}:\n{e.details()}",
            )
        except Exception as e:
            QMessageBox.critical(
                self, "Error", f"No se pudo crear la cuenta:\n{e}"
            )

    def iniciar_sesion(self):
        usuario = self.lineEdit.text().strip()
        contrasena = self.lineEdit_2.text().strip()
        ip = self.lineEdit_3.text().strip()
        puerto = self.lineEdit_4.text().strip()

        if not all([usuario, contrasena, ip, puerto]):
            QMessageBox.warning(
                self,
                "Datos incompletos",
                "Llena usuario, contraseña, IP y puerto.",
            )
            return

        if not puerto.isdigit():
            QMessageBox.warning(
                self, "Puerto inválido", "El puerto debe ser un número."
            )
            return

        try:
            with grpc.insecure_channel(f"{ip}:{puerto}") as canal:
                stub = chat_pb2_grpc.ChatServiceStub(canal)
                peticion = chat_pb2.PeticionLogin(
                    usuario=usuario,
                    contrasena=contrasena,
                )
                respuesta = stub.IniciarSesion(peticion, timeout=5)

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
                host=ip,
                port=int(puerto),
            )
            self.ventana_principal.show()
            self.close()

        except grpc.RpcError as e:
            QMessageBox.critical(
                self,
                "Servidor no disponible",
                f"No se pudo conectar a {ip}:{puerto}:\n{e.details()}",
            )
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Ocurrió un problema:\n{e}")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    login = VentanaLogin()
    login.show()
    sys.exit(app.exec())