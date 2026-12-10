"""Raccordement au récepteur CAN existant et à une étiquette Qt."""
from PyQt6.QtCore import QObject, QTimer
from PyQt6.QtWidgets import QLabel, QComboBox
from modules.diagnostic_t11 import DiagnosticT11


class DiagnosticT11Qt(QObject):
    def __init__(self, transport, page):
        super().__init__(page)
        self.diagnostic = DiagnosticT11(transport.envoyer)
        self.choix_place = QComboBox(page)
        self.choix_place.addItems([f"E{e}.{p}" for e in (1, 2) for p in range(1, 8)])
        self.choix_place.setCurrentText("E1.3")
        page.layout().addWidget(QLabel("Place observée (diagnostic)", page))
        page.layout().addWidget(self.choix_place)
        self.etiquette = QLabel(page)
        self.etiquette.setWordWrap(True)
        page.layout().addWidget(self.etiquette)
        self.etiquette.setText(self.diagnostic.texte(self.choix_place.currentText()))
        self.choix_place.currentTextChanged.connect(lambda _: self.actualiser())
        transport.trame_recue.connect(self.diagnostic.recevoir)
        self.rafraichissement = QTimer(self)
        self.rafraichissement.setInterval(250)
        self.rafraichissement.timeout.connect(self.actualiser)
        self.rafraichissement.start()
        self.lecture_ir = QTimer(self)
        self.lecture_ir.setInterval(2000)
        self.lecture_ir.timeout.connect(self.demander_ir)
        self.lecture_ir.start()
        self.demander_ir()

    def actualiser(self):
        self.etiquette.setText(self.diagnostic.texte(self.choix_place.currentText()))

    def demander_ir(self):
        try:
            self.diagnostic.demander_ir()
        except OSError as erreur:
            print(f'[T11 diagnostic] CAN : {erreur}', flush=True)
            self.lecture_ir.stop()
            self.diagnostic.etat.places = None
            self.diagnostic.etat.rampe = None

    def arreter(self):
        self.lecture_ir.stop()
        self.rafraichissement.stop()
