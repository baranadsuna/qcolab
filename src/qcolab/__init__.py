"""QColab: run Python work from QGIS on your own Google Colab machine."""


def classFactory(iface):  # noqa: N802 (name required by QGIS)
    from .plugin import QColabPlugin
    return QColabPlugin(iface)
