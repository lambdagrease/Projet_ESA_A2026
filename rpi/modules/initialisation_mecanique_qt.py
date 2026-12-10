"""Fenêtre de référencement au démarrage, pilotée par QTimer et le CAN existant."""
from PyQt6.QtCore import QObject, QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout
from modules.initialisation_mecanique import InitialisationMecanique


class InitialisationMecaniqueQt(QObject):
    terminee = pyqtSignal()

    def __init__(self, transport, dossier, fenetre):
        super().__init__(fenetre)
        self.dialogue = QDialog(fenetre)
        self.dialogue.setWindowTitle('Initialisation mécanique ESA')
        self.dialogue.setWindowModality(Qt.WindowModality.ApplicationModal)
        layout = QVBoxLayout(self.dialogue)
        self.texte = QLabel(self.dialogue)
        self.texte.setWordWrap(True)
        layout.addWidget(self.texte)
        self.bouton = QPushButton('Confirmer banc prêt et initialiser', self.dialogue)
        self.arret = QPushButton('Annuler / demander arrêt', self.dialogue)
        layout.addWidget(self.bouton)
        layout.addWidget(self.arret)
        self.core = InitialisationMecanique(transport.envoyer, dossier, self.actualiser)
        self.texte.setText(self.core.message)
        self.bouton.clicked.connect(self.confirmer)
        self.arret.clicked.connect(self.annuler)
        self.dialogue.rejected.connect(self.core.annuler)
        transport.trame_recue.connect(self.core.recevoir)
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.core.tick)
        self.timer.start()

    @property
    def pret(self):
        return self.core.pret

    def ouvrir(self):
        self.dialogue.open()

    def confirmer(self):
        if self.core.etat == 'attente_operateur':
            self.core.demarrer()
        elif self.core.etat == 'confirmation_load':
            self.core.confirmer_load()

    def actualiser(self, message):
        print('[INIT]', message, flush=True)
        self.texte.setText(message)
        etat = self.core.etat
        self.bouton.setEnabled(etat in ('attente_operateur', 'confirmation_load'))
        if etat == 'confirmation_load':
            self.bouton.setText('Confirmer plateforme alignée à LOAD')
        if etat == 'termine':
            self.dialogue.accept()
            self.terminee.emit()
        elif etat == 'defaut':
            self.arret.setText('Fermer')

    def annuler(self):
        if self.core.etat == 'defaut':
            self.dialogue.reject()
        else:
            self.core.annuler()

    def fermer(self):
        self.core.annuler()
        self.timer.stop()
