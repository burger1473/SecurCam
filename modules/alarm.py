# /modules/alarm.py

import time
import threading 
from .notification import send_notification_to_user

estado_central = 1  # 0: desactivada, 1: activada

class Alarm:
    def __init__(self):
        self.state = True   # Estado de la alarma (activada/desactivada)
        self.status = False  # Estado actual (disaparada/no trigger)
        self.retardo = 10    # Retardo en segundos
        self.trigger = False
        self.sending_signal = False
        self.start_time = None
        self.thread = None
        self.is_running = False # Controla la vida del hilo de captura

        if self.thread is None or not self.thread.is_alive():
            self.is_running = True
            self.thread = threading.Thread(target=self._hilo, daemon=True)
            self.thread.start()
            print(f"Iniciando hilo de alarma...")

    def update_state_with_central(self):
        """Obtiene estado de alarma por get HTTP."""
        global estado_central
        internal_state = estado_central
        if internal_state == 0:
            self.state = False
        elif internal_state == 1:
            self.state = True
        
        internal_status = 0
        if internal_status == 0:
            self.status = False
        elif internal_status == 1:
            self.status = True

    def central_send_signal():
        """Envia señal para disparar alarma."""
        # Aquí se implementaría la lógica real para comunicarse con la central
        pass
    
    def central_set_state(self, state):
        """Envia señal de activado/desactivado de alarma a la central."""
        global estado_central
        if state == True:
            print("Alarm - Enviando señal de ACTIVACIÓN a la central...")
            estado_central = 1
        else:
            print("Alarm - Enviando señal de DESACTIVACIÓN a la central...")
            estado_central = 0
    
    def set_buzzer(self, state):
        """Activa o desactiva el buzzer local."""
        if state:
            print("Alarm - Buzzer ACTIVADO")
        else:
            print("Alarm - Buzzer DESACTIVADO")

    def _hilo(self):
        """
        🚨 HILO DE FONDO: Bucle continuo
        """
        
        while self.is_running:
            self.update_state_with_central() # Actualiza estado con la central receptora
            if self.trigger and self.state:
                if not self.sending_signal:
                    print("Alarm - ALARMA ACTIVADA")
                    self.start_time = time.time()
                    self.sending_signal = True
                    self.set_buzzer(True)

                elif self.sending_signal and self.start_time:
                    elapsed = time.time() - self.start_time
                    if elapsed >= self.retardo:
                        print("Alarm - Señal enviada a central receptora")
                        self.central_send_signal()
                        self.start_time = None

            time.sleep(0.1) # Pausa breve para el ciclo de reconexión

        # self.release()

    def get_state_alarm(self):
        """Retorna estado de alarma."""
        return self.state

    def trigger_alarm(self, menssage):
        """Dispara alarma."""
        if self.state:
            send_notification_to_user("burger", "Alerta SecurCam", menssage)
        # send_notification_to_user("anto", "Alerta SecurCam", menssage)
        self.trigger = True

    def reset_alarm(self):
        """Elimina disparo antes de que se envie señal a central."""
        if self.sending_signal and self.start_time == None:
            set_alarm(self, state=False)
        self.trigger = False
        self.sending_signal = False
        self.start_time = None
        self.set_buzzer(False)
    
    def set_alarm(self, state: bool):
        """Envia señal de activado/desactivado de alarma a la central."""
        self.update_state_with_central()
        if state != self.state:
            self.central_set_state(state)
            time.sleep(1) # tiempo de espera por respuesta
            for i in range(5):
                self.update_state_with_central()
                if self.state == state:
                    break
                else:
                    self.central_set_state(state)
                time.sleep(1) # tiempo de espera por respuesta
        self.trigger = False
        self.sending_signal = False
        self.start_time = None
        if state == False:
            self.set_buzzer(False)

    def stop(self):
        """Detiene el hilo de captura."""
        self.is_running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2)
        # self.release()