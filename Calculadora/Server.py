from xmlrpc.server import SimpleXMLRPCServer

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

servidor = SimpleXMLRPCServer(("localhost", 8000))
print("Servidor RPC escuchando en el puerto 8000...")

servidor.register_function(sumar, "sumar")
servidor.register_function(Restar, "restar")
servidor.register_function(Multiplicar, "multiplicar")
servidor.register_function(Dividir, "dividir")

servidor.serve_forever()