from xmlrpc.server import SimpleXMLRPCServer
from socketserver import ThreadingMixIn
import os
from dotenv import load_dotenv

load_dotenv()

host = os.getenv("HOST", "0.0.0.0")
puerto = int(os.getenv("PUERTO", 3062))

def sumar(numeros):
    print(f"Sumando {numeros}...")
    return sum(numeros)

def restar(numeros):
    print(f"Restando {numeros}...")
    res = numeros[0]
    for n in numeros[1:]:
        res -= n
    return res

def multiplicar(numeros):
    print(f"Multiplicando {numeros}...")
    res = 1
    for n in numeros:
        res *= n
    return res

def dividir(numeros):
    print(f"Dividiendo {numeros}...")
    res = numeros[0]
    for n in numeros[1:]:
        if n == 0:
            raise ValueError("No se puede dividir entre cero.")
        res /= n
    return res

def modulo(numeros):
    print(f"Módulo de {numeros}...")
    if len(numeros) != 2:
        raise ValueError("La operación de módulo solo acepta 2 números (a, b).")
    if numeros[1] == 0:
        raise ValueError("No se puede calcular módulo entre cero.")
    return numeros[0] % numeros[1]

def potencia(numeros):
    print(f"Potencia de {numeros}...")
    res = numeros[0]
    for n in numeros[1:]:
        res **= n
    return res

def raiz(numeros):
    print(f"Raíz de {numeros}...")
    if len(numeros) == 1:
        if numeros[0] < 0:
            raise ValueError("No se puede calcular raíz cuadrada de un número negativo.")
        return numeros[0] ** 0.5
    elif len(numeros) == 2:
        a, n = numeros[0], numeros[1]
        if n == 0:
            raise ValueError("El índice de la raíz no puede ser cero.")
        if a < 0 and n % 2 == 0:
            raise ValueError("No se puede calcular raíz par de un número negativo.")
        return a ** (1 / n)
    else:
        raise ValueError("La operación de raíz solo acepta 1 o 2 números (número, índice).")

class ThreadedXMLRPCServer(ThreadingMixIn, SimpleXMLRPCServer):
    pass

servidor = ThreadedXMLRPCServer((host, puerto), allow_none=True)
print(f"Servidor RPC escuchando en {host}:{puerto}...")

servidor.register_function(sumar, "sumar")
servidor.register_function(restar, "restar")
servidor.register_function(multiplicar, "multiplicar")
servidor.register_function(dividir, "dividir")
servidor.register_function(modulo, "modulo")
servidor.register_function(potencia, "potencia")
servidor.register_function(raiz, "raiz")

servidor.serve_forever()