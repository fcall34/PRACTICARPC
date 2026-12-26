import sys
import xmlrpc.client
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QPushButton, QLabel, QMessageBox
)
from PySide6.QtCore import Qt, QThread, Signal

import os
from dotenv import load_dotenv

# Carga las variables del archivo .env al entorno
load_dotenv()

urlglobal = os.getenv("RPC_URL", "http://localhost:3061/")


# 1. Hilo dedicado para hacer la petición al servidor RPC
class WorkerRPC(QThread):
    # Señales para comunicar el resultado o error de vuelta a la interfaz
    resultado_listo = Signal(object)
    error_ocurrido = Signal(str)

    def __init__(self, url, operacion, a, b):
        super().__init__()
        self.url = url
        self.operacion = operacion
        self.a = a
        self.b = b

    def run(self):
        # Todo lo que está aquí corre en segundo plano (no congela la ventana)
        try:
            proxy = xmlrpc.client.ServerProxy(self.url)

            if self.operacion == "sumar":
                res = proxy.sumar(self.a, self.b)
            elif self.operacion == "restar":
                res = proxy.restar(self.a, self.b)
            elif self.operacion == "multiplicar":
                res = proxy.multiplicar(self.a, self.b)
            elif self.operacion == "dividir":
                res = proxy.dividir(self.a, self.b)
            else:
                raise ValueError("Operación no válida.")

            self.resultado_listo.emit(res)

        except xmlrpc.client.Fault as e:
            self.error_ocurrido.emit(f"El servidor reportó un error:\n{e.faultString}")
        except ConnectionRefusedError:
            self.error_ocurrido.emit(
                f"No se pudo conectar a {self.url}.\nAsegúrate de que servidor.py esté ejecutándose."
            )
        except Exception as e:
            self.error_ocurrido.emit(f"Error inesperado:\n{e}")


# 2. Ventana principal
class CalculadoraRPC(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Cliente RPC - Calculadora (con QThread)")
        self.resize(320, 220)
        self.url_servidor = urlglobal
        self.worker = None  # Guardamos referencia para que Python no destruya el hilo antes de tiempo

        self.crear_interfaz()

    def crear_interfaz(self):
        layout_principal = QVBoxLayout()

        self.input_a = QLineEdit()
        self.input_a.setPlaceholderText("Ingresa el primer número (a)")
        layout_principal.addWidget(self.input_a)

        self.input_b = QLineEdit()
        self.input_b.setPlaceholderText("Ingresa el segundo número (b)")
        layout_principal.addWidget(self.input_b)

        layout_botones = QHBoxLayout()
        self.botones = []
        operaciones = [
            ("+", "sumar"),
            ("-", "restar"),
            ("×", "multiplicar"),
            ("÷", "dividir")
        ]

        for simbolo, nombre_op in operaciones:
            boton = QPushButton(simbolo)
            boton.setStyleSheet("font-size: 16px; font-weight: bold; padding: 8px;")
            boton.clicked.connect(lambda checked, op=nombre_op: self.ejecutar_operacion(op))
            layout_botones.addWidget(boton)
            self.botones.append(boton)

        layout_principal.addLayout(layout_botones)

        self.label_resultado = QLabel("Resultado: -")
        self.label_resultado.setAlignment(Qt.AlignCenter)
        self.label_resultado.setStyleSheet("font-size: 18px; margin-top: 10px;")
        layout_principal.addWidget(self.label_resultado)

        self.setLayout(layout_principal)

    def cambiar_estado_botones(self, habilitados):
        for boton in self.botones:
            boton.setEnabled(habilitados)

    def ejecutar_operacion(self, operacion):
        try:
            a = float(self.input_a.text())
            b = float(self.input_b.text())
        except ValueError:
            QMessageBox.warning(self, "Error de entrada", "Por favor ingresa números válidos.")
            return

        # Desactivar botones y mostrar estado mientras el servidor responde
        self.cambiar_estado_botones(False)
        self.label_resultado.setText("Calculando...")

        # Crear e iniciar el hilo secundario
        self.worker = WorkerRPC(self.url_servidor, operacion, a, b)
        self.worker.resultado_listo.connect(self.mostrar_resultado)
        self.worker.error_ocurrido.connect(self.mostrar_error)
        self.worker.finished.connect(lambda: self.cambiar_estado_botones(True))
        self.worker.start()

    def mostrar_resultado(self, resultado):
        if isinstance(resultado, float) and resultado.is_integer():
            resultado = int(resultado)
        self.label_resultado.setText(f"Resultado: {resultado}")

    def mostrar_error(self, mensaje):
        self.label_resultado.setText("Resultado: Error")
        QMessageBox.critical(self, "Error", mensaje)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    ventana = CalculadoraRPC()
    ventana.show()
    sys.exit(app.exec())