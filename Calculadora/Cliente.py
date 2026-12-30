import sys
import xmlrpc.client
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QPushButton, QLabel, QMessageBox
)
from PySide6.QtCore import Qt, QThread, Signal

import os
from dotenv import load_dotenv

load_dotenv()

urlglobal = os.getenv("RPC_URL", "http://localhost:3062/")


class WorkerRPC(QThread):
    resultado_listo = Signal(object)
    error_ocurrido = Signal(str)

    def __init__(self, url, operacion, numeros):
        super().__init__()
        self.url = url
        self.operacion = operacion
        self.numeros = numeros

    def run(self):
        try:
            proxy = xmlrpc.client.ServerProxy(self.url)
            metodo = getattr(proxy, self.operacion)
            res = metodo(self.numeros)
            self.resultado_listo.emit(res)

        except xmlrpc.client.Fault as e:
            self.error_ocurrido.emit(f"El servidor reportó un error:\n{e.faultString}")
        except ConnectionRefusedError:
            self.error_ocurrido.emit(
                f"No se pudo conectar a {self.url}.\nAsegúrate de que server.py esté ejecutándose."
            )
        except Exception as e:
            self.error_ocurrido.emit(f"Error inesperado:\n{e}")


class CalculadoraRPC(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Calculadora")
        self.resize(380, 270)
        self.url_servidor = urlglobal
        self.worker = None

        self.crear_interfaz()

    def crear_interfaz(self):
        layout_principal = QVBoxLayout()

        self.label_instruccion = QLabel("Ingresa los números separados por comas")
        layout_principal.addWidget(self.label_instruccion)

        # Campo de entrada + botón de borrado rápido
        self.input_numeros = QLineEdit()
        self.input_numeros.setPlaceholderText("Ejemplo: 10.5, 2.5")
        self.input_numeros.setStyleSheet("font-size: 14px; padding: 6px;")
        layout_principal.addWidget(self.input_numeros)

        # Fila de botones de borrado
        layout_borrado = QHBoxLayout()
        btn_borrar_uno = QPushButton("Borrar último")
        btn_borrar_uno.setStyleSheet("font-size: 13px; padding: 6px;")
        btn_borrar_uno.clicked.connect(self.borrar_ultimo)

        btn_borrar_todo = QPushButton("C Borrar todo")
        btn_borrar_todo.setStyleSheet("font-size: 13px; padding: 6px; font-weight: bold;")
        btn_borrar_todo.clicked.connect(self.borrar_todo)

        layout_borrado.addWidget(btn_borrar_uno)
        layout_borrado.addWidget(btn_borrar_todo)
        layout_principal.addLayout(layout_borrado)

        self.botones = []

        # Primera fila de operaciones
        layout_fila1 = QHBoxLayout()
        operaciones_fila1 = [
            ("+", "sumar"),
            ("-", "restar"),
            ("×", "multiplicar"),
            ("÷", "dividir")
        ]

        for simbolo, nombre_op in operaciones_fila1:
            boton = QPushButton(simbolo)
            boton.setStyleSheet("font-size: 16px; font-weight: bold; padding: 8px;")
            boton.clicked.connect(lambda checked, op=nombre_op: self.ejecutar_operacion(op))
            layout_fila1.addWidget(boton)
            self.botones.append(boton)

        layout_principal.addLayout(layout_fila1)

        # Segunda fila de operaciones
        layout_fila2 = QHBoxLayout()
        operaciones_fila2 = [
            ("√ Raíz", "raiz"),
            ("% Módulo", "modulo"),
            ("^ Potencia", "potencia")
        ]

        for simbolo, nombre_op in operaciones_fila2:
            boton = QPushButton(simbolo)
            boton.setStyleSheet("font-size: 14px; font-weight: bold; padding: 8px;")
            boton.clicked.connect(lambda checked, op=nombre_op: self.ejecutar_operacion(op))
            layout_fila2.addWidget(boton)
            self.botones.append(boton)

        layout_principal.addLayout(layout_fila2)

        self.label_resultado = QLabel("Resultado: -")
        self.label_resultado.setAlignment(Qt.AlignCenter)
        self.label_resultado.setStyleSheet("font-size: 18px; margin-top: 10px;")
        layout_principal.addWidget(self.label_resultado)

        self.setLayout(layout_principal)

    def borrar_ultimo(self):
        texto = self.input_numeros.text().rstrip()
        if not texto:
            return
        if "," in texto:
            # Elimina solo el último número después de la última coma
            partes = [p.strip() for p in texto.split(",") if p.strip()]
            if len(partes) > 1:
                self.input_numeros.setText(", ".join(partes[:-1]))
            else:
                self.input_numeros.clear()
        else:
            # Si solo hay un número, borra el último dígito/carácter
            self.input_numeros.setText(texto[:-1])
        self.input_numeros.setFocus()

    def borrar_todo(self):
        self.input_numeros.clear()
        self.label_resultado.setText("Resultado: -")
        self.input_numeros.setFocus()

    def cambiar_estado_botones(self, habilitados):
        for boton in self.botones:
            boton.setEnabled(habilitados)

    def ejecutar_operacion(self, operacion):
        texto = self.input_numeros.text().strip()
        if not texto:
            QMessageBox.warning(self, "Error de entrada", "Por favor ingresa al menos un número.")
            return

        try:
            numeros = [float(x.strip()) for x in texto.split(",") if x.strip()]
            if len(numeros) == 0:
                raise ValueError
        except ValueError:
            QMessageBox.warning(
                self, "Error de entrada",
                "Formato inválido. Ingresa números válidos (enteros o decimales) separados por comas."
            )
            return

        # Validaciones específicas de cantidad de números
        if operacion == "modulo" and len(numeros) != 2:
            QMessageBox.warning(
                self, "Cantidad incorrecta",
                "La operación 'módulo' requiere exactamente 2 números (ej: 10.5, 3)."
            )
            return
        elif operacion == "raiz" and len(numeros) not in (1, 2):
            QMessageBox.warning(
                self, "Cantidad incorrecta",
                "La operación 'raíz' solo acepta 1 número (raíz cuadrada) o 2 números (número, índice)."
            )
            return
        elif operacion not in ("raiz", "modulo") and len(numeros) < 2:
            QMessageBox.warning(
                self, "Faltan datos",
                f"La operación '{operacion}' requiere al menos 2 números."
            )
            return

        self.cambiar_estado_botones(False)
        self.label_resultado.setText("Calculando...")

        self.worker = WorkerRPC(self.url_servidor, operacion, numeros)
        self.worker.resultado_listo.connect(self.mostrar_resultado)
        self.worker.error_ocurrido.connect(self.mostrar_error)
        self.worker.finished.connect(lambda: self.cambiar_estado_botones(True))
        self.worker.start()

    def mostrar_resultado(self, resultado):
        if isinstance(resultado, float):
            if resultado.is_integer():
                resultado = int(resultado)
            else:
                resultado = round(resultado, 10)
        self.label_resultado.setText(f"Resultado: {resultado}")

    def mostrar_error(self, mensaje):
        self.label_resultado.setText("Resultado: Error")
        QMessageBox.critical(self, "Error", mensaje)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    ventana = CalculadoraRPC()
    ventana.show()
    sys.exit(app.exec())