MENSAJERIA INSTANTAENA CON GRPC

FAVOR DE INSTALAR 

##WINDOWS: 

pip intall requirements.txt

##LINUX/MACOS

Crear venv

python3 -m venv .venv

source .venv/bin/activate

pip intall -r requirements.txt

Para salir del entorno virtual:

deactivate

Obtener archivos para grpc: 

python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. chat.proto