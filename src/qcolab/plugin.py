"""QGIS entry point: a toolbar button and a Web menu entry that open the QColab panel."""

import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

ICON = os.path.join(os.path.dirname(__file__), "icons", "icon.png")


class QColabPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.dock = None

    def initGui(self):  # noqa: N802 (QGIS API)
        self.action = QAction(QIcon(ICON), "QColab", self.iface.mainWindow())
        self.action.setToolTip("QColab: run Python work on your own Google Colab")
        self.action.setCheckable(True)
        self.action.toggled.connect(self.toggle)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToWebMenu("QColab", self.action)

    def toggle(self, show):
        if show and self.dock is None:
            from .dock import QColabDock
            self.dock = QColabDock(self.iface, self.iface.mainWindow())
            self.dock.visibilityChanged.connect(self.action.setChecked)
            self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
        if self.dock is not None:
            self.dock.setVisible(show)

    def unload(self):
        if self.dock is not None:
            self.dock.shutdown()
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None
        if self.action is not None:
            self.iface.removePluginWebMenu("QColab", self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None
