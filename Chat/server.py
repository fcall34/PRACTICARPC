import asyncio
import grpc
import chat_pb2
import chat_pb2_grpc

from dbs.mssql import (
    guardar_mensaje_canal,
    guardar_mensaje_grupo,
    guardarMensajeUnoAUno,
    obtener_miembros_grupo,
    recuperar_historial_canal,
    recuperar_historial_grupo,
    recuperarHistorialUnoAUno,
)


class ChatServicer(chat_pb2_grpc.ChatServiceServicer):
    def __init__(self):
        # Mapea nombre_lower -> {"user_id": str, "name": str, "queue": asyncio.Queue}
        self.clientes: dict[str, dict] = {}

    async def _broadcast(self, evento: chat_pb2.EventoServidor, excluir: str | None = None):
        for clave, info in list(self.clientes.items()):
            if excluir and clave == excluir:
                continue
            await info["queue"].put(evento)

    async def _broadcast_usuarios(self):
        nombres = [info["name"] for info in self.clientes.values()]
        evento = chat_pb2.EventoServidor(
            lista_usuarios=chat_pb2.ListaUsuarios(usuarios=nombres)
        )
        await self._broadcast(evento)

    async def ConectarChat(self, request_iterator, context):
        metadata = dict(context.invocation_metadata())
        user_id = metadata.get("user-id", "").strip()
        user_name = metadata.get("user-name", "").strip()
        clave_user = user_name.lower()

        if not user_name:
            return

        # Validar sesión duplicada
        duplicado = any(
            (user_id and info["user_id"] == user_id) or clave == clave_user
            for clave, info in self.clientes.items()
        )
        if duplicado:
            yield chat_pb2.EventoServidor(sesion_duplicada=True)
            return

        cola = asyncio.Queue()
        self.clientes[clave_user] = {
            "user_id": user_id,
            "name": user_name,
            "queue": cola,
        }
        print(f"[+] Conectado: {user_name}")
        await self._broadcast_usuarios()

        async def leer_entrantes():
            try:
                async for req in request_iterator:
                    tipo = req.WhichOneof("tipo")

                    if tipo == "mensaje_global":
                        ev = chat_pb2.EventoServidor(
                            mensaje_global=chat_pb2.MensajeGlobal(
                                remitente=user_name,
                                contenido=req.mensaje_global.contenido,
                            )
                        )
                        await self._broadcast(ev, excluir=clave_user)

                    elif tipo == "mensaje_privado":
                        m = req.mensaje_privado
                        await asyncio.to_thread(
                            guardarMensajeUnoAUno,
                            remitente=user_name,
                            destinatario=m.destinatario,
                            contenido=m.contenido,
                        )
                        destino = self.clientes.get(m.destinatario.lower())
                        if destino:
                            await destino["queue"].put(
                                chat_pb2.EventoServidor(
                                    mensaje_privado=chat_pb2.MensajePrivado(
                                        remitente=user_name,
                                        destinatario=m.destinatario,
                                        contenido=m.contenido,
                                    )
                                )
                            )

                    elif tipo == "mensaje_grupo":
                        m = req.mensaje_grupo
                        ok = await asyncio.to_thread(
                            guardar_mensaje_grupo, m.id_grupo, user_name, m.contenido
                        )
                        if not ok:
                            continue
                        miembros = await asyncio.to_thread(obtener_miembros_grupo, m.id_grupo)
                        miembros_lower = {u.strip().lower() for u in miembros if u.strip()}
                        ev = chat_pb2.EventoServidor(
                            mensaje_grupo=chat_pb2.MensajeGrupo(
                                id_grupo=m.id_grupo,
                                remitente=user_name,
                                contenido=m.contenido,
                            )
                        )
                        for clave, info in list(self.clientes.items()):
                            if clave in miembros_lower and clave != clave_user:
                                await info["queue"].put(ev)

                    elif tipo == "mensaje_canal":
                        m = req.mensaje_canal
                        ok = await asyncio.to_thread(
                            guardar_mensaje_canal, m.id_canal, user_name, m.contenido
                        )
                        if not ok:
                            await cola.put(
                                chat_pb2.EventoServidor(
                                    aviso=chat_pb2.AvisoSistema(
                                        texto="Solo el creador del canal puede enviar mensajes."
                                    )
                                )
                            )
                            continue
                        ev = chat_pb2.EventoServidor(
                            mensaje_canal=chat_pb2.MensajeCanal(
                                id_canal=m.id_canal,
                                remitente=user_name,
                                contenido=m.contenido,
                            )
                        )
                        await self._broadcast(ev, excluir=clave_user)

                    elif tipo == "nuevo_grupo":
                        ng = req.nuevo_grupo
                        miembros_set = {u.strip().lower() for u in ng.miembros if u.strip()}
                        ev = chat_pb2.EventoServidor(nuevo_grupo=ng)
                        for clave, info in list(self.clientes.items()):
                            if clave in miembros_set:
                                await info["queue"].put(ev)

                    elif tipo == "nuevo_canal":
                        ev = chat_pb2.EventoServidor(nuevo_canal=req.nuevo_canal)
                        await self._broadcast(ev)

            except (grpc.aio.AioRpcError, asyncio.CancelledError):
                pass

        tarea_lectura = asyncio.create_task(leer_entrantes())
        try:
            while True:
                evento_saliente = await cola.get()
                yield evento_saliente
        finally:
            tarea_lectura.cancel()
            self.clientes.pop(clave_user, None)
            print(f"[-] Desconectado: {user_name}")
            await self._broadcast_usuarios()

    # ==================== HISTORIALES (UNARY RPC) ====================
    async def ObtenerHistorialPrivado(self, request, context):
        registros = await asyncio.to_thread(
            recuperarHistorialUnoAUno,
            usuario_actual=request.usuario_actual,
            usuario_objetivo=request.usuario_objetivo,
        )
        return chat_pb2.RespuestaHistorial(
            mensajes=[
                chat_pb2.MensajeHistorial(
                    remitente=m.get("remitente", ""),
                    contenido=m.get("contenido", ""),
                    fecha_envio=str(m.get("fecha_envio", "")),
                )
                for m in registros
            ]
        )

    async def ObtenerHistorialGrupo(self, request, context):
        registros = await asyncio.to_thread(
            recuperar_historial_grupo,
            id_grupo=request.id_grupo,
            usuario_solicitante=request.usuario_solicitante,
        )
        return chat_pb2.RespuestaHistorial(
            mensajes=[
                chat_pb2.MensajeHistorial(
                    remitente=m.get("remitente", ""),
                    contenido=m.get("contenido", ""),
                    fecha_envio=str(m.get("fecha_envio", "")),
                )
                for m in registros
            ]
        )

    async def ObtenerHistorialCanal(self, request, context):
        registros = await asyncio.to_thread(
            recuperar_historial_canal,
            id_canal=request.id_canal,
        )
        return chat_pb2.RespuestaHistorial(
            mensajes=[
                chat_pb2.MensajeHistorial(
                    remitente=m.get("remitente", ""),
                    contenido=m.get("contenido", ""),
                    fecha_envio=str(m.get("fecha_envio", "")),
                )
                for m in registros
            ]
        )


async def iniciar_servidor():
    servidor = grpc.aio.server()
    chat_pb2_grpc.add_ChatServiceServicer_to_server(ChatServicer(), servidor)
    servidor.add_insecure_port("0.0.0.0:3062")
    print("Servidor gRPC escuchando en 0.0.0.0:3062...")
    await servidor.start()
    await servidor.wait_for_termination()


if __name__ == "__main__":
    asyncio.run(iniciar_servidor())