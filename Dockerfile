# Usa una imagen oficial de Python como base
FROM python:3.9-slim

# Instalar dependencias del sistema para OpenCV
RUN apt-get update && apt-get install -y \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
    
# Establece el directorio de trabajo dentro del contenedor
WORKDIR /app

# Copia el archivo requirements.txt dentro del contenedor
COPY requirements.txt .

# Instala las dependencias de Python
RUN pip install --no-cache-dir -r requirements.txt

# Copia todo el código de la aplicación al contenedor
COPY . .

# Expone el puerto en el que la aplicación corre, si es necesario
# Por ejemplo, si tu app corre en el puerto 5000:
EXPOSE 5000

# Comando para ejecutar la aplicación
CMD ["python3", "run.py"]
