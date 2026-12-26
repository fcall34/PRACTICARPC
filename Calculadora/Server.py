from xmlrpc.server import SimpleXMLRPCServer
from socketserver import ThreadingMixIn
import os
from dotenv import load_dotenv

# Carga las variables del archivo .env al entorno
load_dotenv()



host = os.getenv("HOST", "0.0.0.0")
puerto = int(os.getenv("PUERTO", 3061))

def sumar(a, b):
    print(f"Calculando {a} + {b}...")
    return a + b


def Restar(a, b):
    print(f"Calculando {a} - {b}...")
    return a - b


def Multiplicar(a, b):
    print(f"Calculando {a} * {b}...")
    return a * b

def Dividir(a, b):
    print(f"Calculando {a} / {b}...")
    if b == 0:
        raise ValueError("No se puede dividir entre cero.")
    return a / b

class ThreadedXMLRPCServer(ThreadingMixIn, SimpleXMLRPCServer):
    pass

servidor = ThreadedXMLRPCServer((host, puerto), allow_none=True)
print(f"Servidor RPC escuchando en el puerto {puerto}...")

servidor.register_function(sumar, "sumar")
servidor.register_function(Restar, "restar")
servidor.register_function(Multiplicar, "multiplicar")
servidor.register_function(Dividir, "dividir")

servidor.serve_forever()