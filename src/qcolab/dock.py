"""The QColab panel: guided one-time setup, plain-language or ready-made jobs, run on Google Colab.

Visual language follows the QCO logo: near-black (#0F0F0F) surfaces, warm light type, orange (#FF8A1E to
#FFB21E) for the primary action and the active choice, green (#6CC077) for 'connected' and 'done'. English by default, Turkish with the EN/TR switch.
"""

import html
import os
import re
import shutil
import time

from qgis.core import (Qgis, QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsCsException,
                       QgsProject, QgsSettings)
from qgis.PyQt.QtCore import Qt, QTimer, QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDockWidget, QFileDialog,
                                 QFormLayout, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                                 QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
                                 QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from .core import colab_cli, google_auth, job, prompt_builder, scripts, secret_store
from .core.net import QColabError
from .ui_motion import GREEN, AccentBar, LogoMark, Motion
from .core.tasks import (STEPS, CliInstallTask, CliRunTask, CliSignInTask, CliStatusTask, PromptCodeTask, RunTask,
                         SignInTask, SignOutTask, VerifyGeminiTask)

SETTINGS = "qcolab/"
DOCS_URL = "https://baranadsuna.github.io/qcolab/"
AI_STUDIO_URL = "https://aistudio.google.com/apikey"
HOWTO_PAGE = os.path.join(os.path.dirname(__file__), "web", "how_it_works", "index.html")
TEXT_RESULT = (".txt", ".csv", ".json", ".md", ".log")
PLUGIN_DIR = os.path.dirname(__file__)

GPU_TYPES = ("T4", "L4", "A100")
GEMINI_MODELS = ("gemini-3.5-flash-lite", "gemini-2.5-pro")
MACHINE_KEYS = ("auto", "gpu", "cpu")

QUICK_EXAMPLES = (
    ("ex_buf", "Draw a 10 m buffer around buildings", "Binalar katmanının etrafına 10 m tampon çiz"),
    ("ex_cent", "Find centroids of every feature", "Her nesnenin merkez noktasını bul"),
    ("ex_area", "Calculate metric area and length", "Alan ve uzunluk hesapla"),
    ("ex_ndvi", "Compute NDVI (red 3, nir 4)", "NDVI hesapla (kırmızı 3, nir 4)"),
    ("ex_test", "Test Colab machine speed", "Colab makine testi yap"),
)


def _version():
    try:
        with open(os.path.join(PLUGIN_DIR, "metadata.txt"), encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("version="):
                    return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


VERSION = _version()

TEXT = {
    "en": {
        "lang": "TR",
        "subtitle": "Heavy work on Google Colab, results on your map",
        "account": "1 · ONE-TIME SETUP",
        "setup_open": "Hide ▴",
        "setup_closed": "Setup ▾",
        "sum_colab_ok": "Colab ready{units}",
        "sum_colab_no": "Colab not connected",
        "sum_colab_wait": "Checking Colab...",
        "sum_colab_inst": "Installing Colab CLI...",
        "sum_ai_ok": "AI ready ({model})",
        "sum_ai_off": "Basic commands only",
        "sum_ai_test": "Checking AI key...",
        "sec_colab": "A · Google Colab (required)",
        "how_colab_install": "1 click installs Colab CLI & opens Google login → pick account → paste code.",
        "how_colab_signin": "Click below → pick your Google account in the browser → paste the code here.",
        "how_colab_ok": "Connected{units}. Your jobs run on your own Google Colab machine.",
        "btn_auto_colab": "Auto-install && Connect Google",
        "signin": "Sign in with Google",
        "signout": "Sign out",
        "signing_out": "Signing out...",
        "stopwait": "Cancel",
        "more": "Connection options",
        "sec_ai": "B · Gemini AI Key (optional)",
        "how_ai_off": "1) Click 'Get free key' → 'Create API key'   2) Paste below & click 'Connect AI'",
        "how_ai_ok": "Connected ({model}). Write any request in plain English or Turkish.",
        "how_ai_env": "Auto-detected from system key ({model}).",
        "ai_key_ph": "Paste Gemini key here (AIza...)",
        "ai_connect": "Connect AI",
        "ai_checking": "Checking...",
        "ai_clear": "Remove",
        "ai_get_key": "Get free key ↗",
        "ai_ok_msg": "Gemini AI connected ({model}).",
        "ai_model": "AI model",
        "step1": "2 · WHAT SHOULD COLAB DO?",
        "mode_prompt": "Write a request",
        "mode_preset": "Ready-made jobs",
        "prompt_ph": "e.g. Draw a 10 m buffer around buildings and merge them",
        "prompt_ai_on": "✦ AI ready ({model}): write anything → Gemini writes Python → Colab runs it",
        "prompt_ai_off": "⚡ Built-in commands work now · Add free Gemini key in Step 1 for any custom request",
        "prompt_matched": "✓ Ready as: {name}",
        "prompt_need_ai": "✦ Custom request: connect a free Gemini key in Step 1 (takes 30 s) or try a built-in chip",
        "ex_buf": "10 m buffer",
        "ex_cent": "Centroids",
        "ex_area": "Area && length",
        "ex_ndvi": "NDVI",
        "ex_test": "Test Colab",
        "needs": "{kind} · {gpu}{extra}",
        "k_none": "no layer", "k_vector": "vector layer", "k_raster": "raster layer", "k_any": "map layer",
        "k_many": "1+ {kind}s", "k_pair": "image (raster) + sample areas (vector)",
        "hint_pair": "Tick two layers: the image and your sample areas.",
        "r_pair": "→ Step 3: tick only one image and one sample layer.",
        "mk_sample": "+ Make an empty sample layer for me",
        "mk_title": "Where should the sample layer be saved?",
        "mk_err": "The sample layer could not be made:\n{err}",
        "mk_help": "The layer is ready and you can draw now.\n\n1. Click on the map around a place you are sure of, for "
                   "example a forest. Right-click to finish.\n2. Type its class name, for example: forest.\n3. Draw at "
                   "least 5 areas for each class, spread over the image. Write the same name the same way every time."
                   "\n4. Then save the edits and press Run.",
        "gpu_yes": "GPU helps", "gpu_no": "CPU", "installs": " · +{pkgs}",
        "show_code": "Show code", "hide_code": "Hide code", "save_code": "Save as...",
        "code_tip": "Inspect or edit the Python code sent to Colab. Editing @param updates the fields.",
        "step2": "3 · LAYERS",
        "hint_layers": "Tick the {kind} to send.",
        "hint_layers_many": "Tick one or more {kind}s to send.",
        "hint_layers_prompt": "Tick the layer(s) to send, or name a layer in your request.",
        "hint_nolayer": "No layer needed for this job.",
        "no_fit": "No {kind} in this project. Add one to QGIS first.",
        "step4": "4 · RUN",
        "r_ok": "✓ Ready. Usually takes 20–60 seconds.",
        "r_install": "→ Step 1: click 'Auto-install & Connect Google'.",
        "r_checking": "→ Checking Google connection...",
        "r_signin": "→ Step 1: click 'Sign in with Google'.",
        "r_prompt": "→ Step 2: write what you want Colab to do (or click a chip).",
        "r_layer": "→ Step 3: tick a {kind}.",
        "r_one": "→ This job uses one layer only. Untick extras in Step 3.",
        "r_wrong": "→ Step 3: tick a {kind}.",
        "result": "RESULT",
        "res_ok": "✓ Done in {secs} s",
        "res_ok_sub": "Ran on Google Colab ({machine}). Machine stopped.",
        "res_layers": "Added to map: {names} (group '{group}').",
        "res_text": "Text result:",
        "res_none": "Colab finished, but no output files were written.",
        "res_fail": "✕ Run did not complete",
        "f_signin": "Not connected to Google. Complete Step 1 and run again.",
        "f_machine": "No free Colab machine available right now. Try again later or choose CPU in Advanced.",
        "f_script": "The Python script stopped with an error on Colab. Details below show the exact cause.",
        "f_cancel": "Cancelled. The Colab machine was stopped.",
        "f_other": "Something went wrong. See details below.",
        "zoom": "Zoom to result",
        "open_folder": "Open folder",
        "details_show": "Show details", "details_hide": "Hide details",
        "adv": "Advanced settings", "adv_open": "▾ Advanced settings", "adv_closed": "▸ Advanced settings",
        "ai_missing_title": "Free-form requests need a free Gemini key",
        "ai_missing_body": "Google Colab runs Python code; it is not an AI chatbot itself.\n\n"
                           "Without a key, QColab runs built-in commands (buffer, dissolve, centroid, "
                           "convex hull, simplify, area/length, clip, NDVI, k-means, machine test).\n\n"
                           "For any custom request:\n"
                           "1. In Step 1 (opened for you), click 'Get free key ↗'\n"
                           "2. Click 'Create API key' and copy it\n"
                           "3. Paste it into QColab and click 'Connect AI'.",
        "machine": "Colab machine",
        "gpu_model": "GPU model",
        "resample": "Raster warp",
        "r_near": "Nearest (classes)", "r_bilinear": "Bilinear (continuous)", "r_cubic": "Cubic (smooth)",
        "own_py": "Open .py...",
        "open_py_tip": "Load your own Python script",
        "only_sel": "Only selected features",
        "to5253": "Send in EPSG:5253 (TUREF / TM27, metres)",
        "anim": "Small animations (panel opening, running, result)",
        "to5253_tip": "Reproject layers before sending so distances and areas on Colab are in metres.",
        "clean_runs": "Clean old runs ({mb:.1f} MB)",
        "clean_done": "Removed {n} old run folder(s), freed {mb:.1f} MB.",
        "clean_none": "Nothing to clean (keeping the latest 3 runs).",
        "m_auto": "Auto", "m_auto_s": "per script",
        "m_gpu": "GPU", "m_gpu_s": "faster ML",
        "m_cpu": "CPU", "m_cpu_s": "saves quota",
        "run": "RUN ON COLAB",
        "cancel": "Cancel",
        "progress": "PROGRESS",
        "s_account": "Google account", "s_machine": "Start Colab machine", "s_send": "Send layers & code",
        "s_install": "Prepare packages", "s_run": "Run Python script", "s_results": "Bring results back",
        "working": "working...",
        "log_ph": "Live logs from QColab and Colab appear here.",
        "results": "All results", "howto": "?  How it works",
        "m_client": "Use my own Google OAuth client file...",
        "m_client_def": "Use the client that comes with QColab",
        "no_client_t": "QColab has no Google sign-in client yet.",
        "no_client_i": "Direct OAuth needs a Google Cloud 'Desktop app' client with Colab API enabled. "
                       "For easiest setup, switch to 'Connect through the Colab CLI' in this menu.",
        "load_client": "Load client file...",
        "ask_signin": "You are not signed in to Google yet. Sign in now?",
        "wait_run": "Wait until the current run finishes.",
        "status_gen": "Gemini is writing the Python script...",
        "status_run": "Running on Google Colab... QGIS stays usable.",
        "units": " · {n} units",
        "acc_installing": "Installing Colab CLI (~1–2 min), then Google login will open automatically...",
        "acc_wait": "Waiting for Google sign-in in your browser...",
        "m_conn_cli": "Connect through the Colab CLI (recommended)",
        "m_conn_oauth": "Connect with QColab's own OAuth (needs client JSON)",
        "m_cli_exe": "Use a custom colab.exe path...",
        "code_title": "Google sign-in code",
        "code_text": "Your browser opened Google's page.\n\n1. Choose your Google account and allow access ('Google Cloud SDK').\n2. Copy the code Google shows.\n3. Paste it here:",
    },
    "tr": {
        "lang": "EN",
        "subtitle": "Ağır iş Google Colab'da, sonuç senin haritanda",
        "account": "1 · TEK SEFERLİK KURULUM",
        "setup_open": "Gizle ▴",
        "setup_closed": "Kurulum ▾",
        "sum_colab_ok": "Colab bağlı{units}",
        "sum_colab_no": "Colab bağlı değil",
        "sum_colab_wait": "Colab kontrol ediliyor...",
        "sum_colab_inst": "Colab CLI kuruluyor...",
        "sum_ai_ok": "AI hazır ({model})",
        "sum_ai_off": "Sadece temel komutlar",
        "sum_ai_test": "AI anahtarı test ediliyor...",
        "sec_colab": "A · Google Colab (zorunlu)",
        "how_colab_install": "Tek tıkla Colab CLI kurulur ve Google girişi açılır → hesabını seç → çıkan kodu yapıştır.",
        "how_colab_signin": "Aşağıya bas → tarayıcıda Google hesabını seç → çıkan kodu buraya yapıştır.",
        "how_colab_ok": "Bağlı{units}. İşler kendi Google Colab makinende çalışır.",
        "btn_auto_colab": "Otomatik kur ve Google'a bağlan",
        "signin": "Google ile giriş yap",
        "signout": "Çıkış",
        "signing_out": "Çıkılıyor...",
        "stopwait": "İptal",
        "more": "Bağlantı seçenekleri",
        "sec_ai": "B · Gemini AI Anahtarı (isteğe bağlı)",
        "how_ai_off": "1) 'Ücretsiz anahtar al' → 'Create API key'   2) Aşağıya yapıştır → 'AI bağla'",
        "how_ai_ok": "Bağlı ({model}). İstediğin her şeyi Türkçe veya İngilizce yazabilirsin.",
        "how_ai_env": "Sistem anahtarından otomatik bağlandı ({model}).",
        "ai_key_ph": "Gemini anahtarını yapıştır (AIza...)",
        "ai_connect": "AI bağla",
        "ai_checking": "Test ediliyor...",
        "ai_clear": "Kaldır",
        "ai_get_key": "Ücretsiz anahtar al ↗",
        "ai_ok_msg": "Gemini AI bağlandı ({model}).",
        "ai_model": "AI modeli",
        "step1": "2 · COLAB NE YAPSIN?",
        "mode_prompt": "Ne istediğini yaz",
        "mode_preset": "Hazır işler",
        "prompt_ph": "Örn: Binalar katmanının etrafına 10 m tampon çiz ve birleştir",
        "prompt_ai_on": "✦ AI hazır ({model}): istediğini yaz → Gemini Python yazar → Colab çalıştırır",
        "prompt_ai_off": "⚡ Yerleşik komutlar hemen çalışır · Her türlü serbest istek için 1. adımdan ücretsiz Gemini anahtarı ekle",
        "prompt_matched": "✓ Algılandı: {name}",
        "prompt_need_ai": "✦ Serbest istek için 1. adımdan ücretsiz Gemini anahtarı bağla (~30 sn) veya hazır çipleri dene",
        "ex_buf": "10 m tampon",
        "ex_cent": "Merkez nokta",
        "ex_area": "Alan hesapla",
        "ex_ndvi": "NDVI",
        "ex_test": "Colab testi",
        "needs": "{kind} · {gpu}{extra}",
        "k_none": "katman yok", "k_vector": "vektör katman", "k_raster": "raster katman", "k_any": "harita katmanı",
        "k_many": "1+ {kind}", "k_pair": "görüntü (raster) + örnek alanlar (vektör)",
        "hint_pair": "İki katman işaretle: görüntü ve örnek alanların.",
        "r_pair": "→ 3. adım: yalnızca bir görüntü ve bir örnek katmanı işaretle.",
        "mk_sample": "+ Bana boş bir örnek katmanı oluştur",
        "mk_title": "Örnek katmanı nereye kaydedilsin?",
        "mk_err": "Örnek katmanı oluşturulamadı:\n{err}",
        "mk_help": "Katman hazır, şimdi çizebilirsin.\n\n1. Haritada ne olduğundan emin olduğun bir yerin çevresine "
                   "tıkla, örneğin bir orman. Bitirmek için sağ tıkla.\n2. Sınıf adını yaz, örneğin: orman.\n3. Her sınıf "
                   "için görüntüye yayılmış en az 5 alan çiz. Aynı sınıfın adını hep aynı yaz.\n4. Sonra düzenlemeleri "
                   "kaydet ve Çalıştır'a bas.",
        "gpu_yes": "GPU hızlandırır", "gpu_no": "CPU", "installs": " · +{pkgs}",
        "show_code": "Kodu göster", "hide_code": "Kodu gizle", "save_code": "Farklı kaydet...",
        "code_tip": "Colab'a gidecek Python kodunu gör veya düzenle. @param düzenlenince alanlar güncellenir.",
        "step2": "3 · KATMANLAR",
        "hint_layers": "Göndermek istediğin {kind} işaretle.",
        "hint_layers_many": "Göndermek için bir veya daha çok {kind} işaretle.",
        "hint_layers_prompt": "Göndereceğin katmanı işaretle veya cümlende adını yaz.",
        "hint_nolayer": "Bu iş için katman gerekmez.",
        "no_fit": "Bu projede {kind} yok. Önce QGIS'e katman ekle.",
        "step4": "4 · ÇALIŞTIR",
        "r_ok": "✓ Hazır. Genelde 20–60 saniye sürer.",
        "r_install": "→ 1. adım: 'Otomatik kur ve Google'a bağlan' düğmesine bas.",
        "r_checking": "→ Google bağlantısı kontrol ediliyor...",
        "r_signin": "→ 1. adım: 'Google ile giriş yap' düğmesine bas.",
        "r_prompt": "→ 2. adım: Colab'ın ne yapmasını istediğini yaz (veya örnek çipe bas).",
        "r_layer": "→ 3. adım: bir {kind} işaretle.",
        "r_one": "→ Bu iş tek katman kullanır. 3. adımda fazlaları kaldır.",
        "r_wrong": "→ 3. adım: bir {kind} işaretle.",
        "result": "SONUÇ",
        "res_ok": "✓ {secs} saniyede bitti",
        "res_ok_sub": "Google Colab ({machine}) çalıştırdı, makine kapatıldı.",
        "res_layers": "Haritana eklendi: {names} ('{group}' grubu).",
        "res_text": "Metin sonucu:",
        "res_none": "Colab bitirdi ama çıktı dosyası oluşmadı.",
        "res_fail": "✕ İşlem tamamlanamadı",
        "f_signin": "Google'a bağlı değilsin. 1. adımı tamamlayıp yeniden dene.",
        "f_machine": "Google şu an boş makine vermiyor. Biraz sonra dene veya Gelişmiş'ten CPU seç.",
        "f_script": "Python scripti Colab'da hatayla durdu. Aşağıdaki ayrıntılar tam hatayı gösterir.",
        "f_cancel": "İptal edildi. Colab makinesi kapatıldı.",
        "f_other": "Bir sorun oluştu. Aşağıdaki ayrıntılara bakabilirsin.",
        "zoom": "Sonuca yakınlaş",
        "open_folder": "Klasörü aç",
        "details_show": "Ayrıntıları göster", "details_hide": "Ayrıntıları gizle",
        "adv": "Gelişmiş ayarlar", "adv_open": "▾ Gelişmiş ayarlar", "adv_closed": "▸ Gelişmiş ayarlar",
        "ai_missing_title": "Serbest istekler için ücretsiz Gemini anahtarı gerekiyor",
        "ai_missing_body": "Google Colab tek başına yapay zekâ değil, Python kodu çalıştıran bulut bilgisayarıdır.\n\n"
                           "Anahtar olmadan QColab yerleşik komutları çalıştırır (tampon, birleştir, merkez nokta, "
                           "dış kabuk, basitleştir, alan/uzunluk, kırp, NDVI, k-means, makine testi).\n\n"
                           "Her türlü özel istek için (30 saniye sürer):\n"
                           "1. Senin için açtığım 1. adımda 'Ücretsiz anahtar al ↗' düğmesine bas\n"
                           "2. 'Create API key' ile anahtarı kopyala\n"
                           "3. QColab'a yapıştır ve 'AI bağla' düğmesine bas.",
        "machine": "Colab makinesi",
        "gpu_model": "GPU modeli",
        "resample": "Raster örnekleme",
        "r_near": "En yakın (sınıf)", "r_bilinear": "Bilinear (sürekli)", "r_cubic": "Kübik (yumuşak)",
        "own_py": ".py aç...",
        "open_py_tip": "Kendi Python scriptini yükle",
        "only_sel": "Sadece seçili nesneler",
        "to5253": "EPSG:5253 olarak gönder (TUREF / TM27, metre)",
        "anim": "Küçük animasyonlar (panel açılışı, çalışma, sonuç)",
        "to5253_tip": "Mesafe ve alanların metre olması için göndermeden önce dönüştürür.",
        "clean_runs": "Eski çalıştırmaları temizle ({mb:.1f} MB)",
        "clean_done": "{n} eski klasör silindi, {mb:.1f} MB açıldı.",
        "clean_none": "Temizlenecek eski klasör yok (son 3 çalışma korunur).",
        "m_auto": "Otomatik", "m_auto_s": "işe göre",
        "m_gpu": "GPU", "m_gpu_s": "hızlı AI/ML",
        "m_cpu": "CPU", "m_cpu_s": "kota korur",
        "run": "COLAB'DA ÇALIŞTIR",
        "cancel": "İptal",
        "progress": "İLERLEME",
        "s_account": "Google hesabı", "s_machine": "Colab makinesini aç", "s_send": "Katmanları ve kodu gönder",
        "s_install": "Paketleri hazırla", "s_run": "Python scriptini çalıştır", "s_results": "Sonuçları geri getir",
        "working": "çalışıyor...",
        "log_ph": "QColab ve Colab'dan gelen canlı loglar burada görünür.",
        "results": "Tüm sonuçlar", "howto": "?  Nasıl çalışır",
        "m_client": "Kendi Google OAuth istemci dosyamı kullan...",
        "m_client_def": "QColab ile gelen istemciyi kullan",
        "no_client_t": "QColab'ın henüz Google giriş istemcisi yok.",
        "no_client_i": "Doğrudan OAuth için Colab API açık bir Google Cloud 'Desktop app' dosyası gerekir. "
                       "En kolay yol bu menüden 'Colab CLI ile bağlan' seçeneğini kullanmaktır.",
        "load_client": "İstemci dosyası yükle...",
        "ask_signin": "Henüz Google'a giriş yapmadın. Şimdi giriş yapılsın mı?",
        "wait_run": "Mevcut işlem bitene kadar bekle.",
        "status_gen": "Gemini Python scriptini yazıyor...",
        "status_run": "Google Colab'da çalışıyor... QGIS kullanılmaya devam edebilir.",
        "units": " · {n} birim",
        "acc_installing": "Colab CLI kuruluyor (~1–2 dk), ardından Google girişi otomatik açılacak...",
        "acc_wait": "Tarayıcıdaki Google girişi bekleniyor...",
        "m_conn_cli": "Colab CLI ile bağlan (önerilen)",
        "m_conn_oauth": "QColab OAuth ile bağlan (istemci JSON gerekir)",
        "m_cli_exe": "Özel colab.exe yolu seç...",
        "code_title": "Google giriş kodu",
        "code_text": "Tarayıcında Google sayfası açıldı.\n\n1. Hesabını seçip izin ver ('Google Cloud SDK').\n2. Google'ın gösterdiği kodu kopyala.\n3. Buraya yapıştır:",
    },
}

QSS = """
QWidget#qcMain { background-color: #0F0F0F; }
QWidget { color: #F2EDE3; font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif; font-size: 11px; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
QFrame#qcHeader { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #161615, stop:1 #1F1810);
    border: 1px solid #302E2A; border-radius: 10px; }
QFrame[class="qcCard"] { background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1D1D1B, stop:1 #191918);
    border: 1px solid #302E2A; border-radius: 9px; }
QFrame[class="qcCard"]:hover { border-color: #45413A; }
QFrame[class="qcCard"][state="ok"] { border-color: #3F7D49; }
QFrame[class="qcCard"][state="fail"] { border-color: #8A4A3C; }
QFrame[class="qcSubBox"] { background-color: #0F0F0F; border: 1px solid #302E2A; border-radius: 7px; }
QLabel[class="qcStep"] { color: #EADFCB; font-size: 11px; font-weight: 700; letter-spacing: 1px; }
QLabel[class="qcHint"] { color: #A79D8B; font-size: 10px; }
QFrame[class="qcRule"] { background-color: #302E2A; max-height: 1px; min-height: 1px; border: none; }
QPushButton {
    background-color: #1D1D1B; color: #F2EDE3; border: 1px solid #45413A;
    border-radius: 6px; padding: 5px 8px; font-weight: 500;
}
QPushButton:hover { background-color: #2A2723; border-color: #FF8A1E; }
QPushButton:focus { border-color: #FF8A1E; }
QPushButton:disabled { color: #6B665C; border-color: #302E2A; }
QPushButton[class="qcChoice"] {
    background-color: #0F0F0F; padding: 6px 6px; font-weight: 600; font-size: 11px; border-radius: 7px;
    text-align: center;
}
QPushButton[class="qcChoice"]:checked { background-color: #FF8A1E; border-color: #FF8A1E; color: #1A0F02; }
QPushButton[class="qcChip"] {
    background-color: #0F0F0F; color: #EADFCB; border: 1px solid #302E2A;
    border-radius: 11px; padding: 2px 8px; font-size: 10px; font-weight: 500;
}
QPushButton[class="qcChip"]:hover { background-color: #2A2723; border-color: #FF8A1E; color: #FFFFFF; }
QPushButton#qcPrimary {
    background-color: qlineargradient(x1:1, y1:0, x2:0, y2:0, stop:0 #FFB21E, stop:1 #FF7A12);
    color: #1A0F02; border: 1px solid #FFB84A; border-radius: 8px;
    font-weight: 700; font-size: 12px; letter-spacing: 1px; padding: 11px 14px;
}
QPushButton#qcPrimary:hover { background-color: qlineargradient(x1:1, y1:0, x2:0, y2:0, stop:0 #FFC74A, stop:1 #FF9236); }
QPushButton#qcPrimary:pressed { background-color: #DE6A0C; border-color: #DE6A0C; padding-top: 12px; padding-bottom: 10px; }
QPushButton#qcPrimary:disabled { background-color: #1D1D1B; border-color: #302E2A; color: #6B665C; }
QPushButton#qcAction {
    background-color: #FF8A1E; color: #1A0F02; border: 1px solid #FF8A1E;
    font-weight: 600; font-size: 11px; padding: 6px 10px; border-radius: 6px;
}
QPushButton#qcAction:hover { background-color: #FFA347; }
QPushButton#qcAction:disabled { background-color: #1D1D1B; border-color: #302E2A; color: #6B665C; }
QPushButton#qcLang { background: transparent; border: 1px solid #45413A; border-radius: 4px; padding: 2px 7px;
    font-weight: 700; font-size: 10px; }
QPushButton#qcLang:hover { background-color: #FF8A1E; border-color: #FF8A1E; color: #1A0F02; }
QPushButton#qcLink { background: transparent; border: none; color: #EADFCB; padding: 0 2px;
    text-decoration: underline; font-size: 10px; }
QPushButton#qcLink:hover { color: #FFFFFF; }
QPushButton#qcLink:disabled { color: #6B665C; }
QPushButton#qcHelp { background-color: #1D1D1B; color: #8FD39A; border: 1px solid #4E9A5A; border-radius: 13px;
    padding: 5px 14px; font-weight: 700; font-size: 11px; }
QPushButton#qcHelp:hover { background-color: #6CC077; border-color: #6CC077; color: #0C1A0E; }
QLabel#qcResultHead { font-size: 15px; font-weight: 700; }
QComboBox, QLineEdit {
    background-color: #0F0F0F; color: #F2EDE3; border: 1px solid #45413A; border-radius: 6px; padding: 4px 8px;
    selection-background-color: #FF8A1E; selection-color: #1A0F02;
}
QComboBox:hover, QLineEdit:focus { border-color: #FF8A1E; }
QComboBox::drop-down { border: none; width: 18px; }
QComboBox QAbstractItemView { background-color: #1D1D1B; color: #F2EDE3; border: 1px solid #302E2A;
    selection-background-color: #FF8A1E; selection-color: #1A0F02; outline: none; }
QListWidget { background-color: #0F0F0F; border: 1px solid #302E2A; border-radius: 6px; padding: 2px; outline: none; }
QListWidget::item { padding: 3px 2px; }
QListWidget::item:hover { background-color: #2A2723; }
QPlainTextEdit { background-color: #0A0A0A; color: #E6DFD2; border: 1px solid #302E2A; border-radius: 6px;
    font-family: Consolas, "Cascadia Mono", monospace; font-size: 10px; selection-background-color: #FF8A1E; selection-color: #1A0F02; }
QPlainTextEdit#qcPrompt {
    background-color: #0F0F0F; color: #F2EDE3; border: 1px solid #45413A; border-radius: 6px; padding: 6px;
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif; font-size: 11px;
}
QPlainTextEdit#qcPrompt:focus { border-color: #FF8A1E; }
QCheckBox { spacing: 6px; }
QCheckBox::indicator, QListWidget::indicator { width: 13px; height: 13px; border: 1px solid #6B665C;
    border-radius: 3px; background-color: #0F0F0F; }
QCheckBox::indicator:checked, QListWidget::indicator:checked { background-color: #FF8A1E; border-color: #FF8A1E; }
QCheckBox::indicator:hover, QListWidget::indicator:hover { border-color: #FF8A1E; }
QMenu { background-color: #1D1D1B; color: #F2EDE3; border: 1px solid #302E2A; padding: 4px; }
QMenu::item { padding: 6px 14px; border-radius: 4px; }
QMenu::item:selected { background-color: #FF8A1E; color: #1A0F02; }
QProgressBar { background-color: #302E2A; border: none; border-radius: 3px; }
QProgressBar::chunk { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6CC077, stop:0.5 #FF8A1E, stop:1 #FFC83A);
    border-radius: 3px; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 0; }
QScrollBar::handle:vertical { background: #45413A; border-radius: 4px; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""

STATE_MARK = {"wait": ("○", "#6B665C"), "active": ("●", "#FF8A1E"), "done": ("✓", "#6CC077"),
              "failed": ("✕", "#E0775F"), "skipped": ("–", "#6B665C")}


def profile_dir():
    return os.path.join(QgsApplication.qgisSettingsDirPath(), "qcolab")


class QColabDock(QDockWidget):
    def __init__(self, iface, parent=None):
        super().__init__("QColab", parent)
        self.setObjectName("QColabDock")
        self.iface = iface
        self.settings = QgsSettings()
        self.lang = self.settings.value(SETTINGS + "lang", "en", type=str)
        if self.lang not in TEXT:
            self.lang = "en"
        self.job_mode = self.settings.value(SETTINGS + "job_mode", "prompt", type=str)
        if self.job_mode not in ("prompt", "preset"):
            self.job_mode = "prompt"
        self.token_path = os.path.join(profile_dir(), "google_token.json")
        self.auth = None
        self.scripts = scripts.bundled()
        self.param_edits = {}
        self.task = None
        self.signin_task = None
        self.signout_task = None
        self.cli_task = None
        self.prompt_task = None
        self.ai_check_task = None
        self._auto_signin_after_install = False
        self._setup_user_toggled = False
        self._ai_from_env = False
        self._ai_error = ""
        self.connection = self.settings.value(SETTINGS + "connection", "cli", type=str)
        self.cli_exe = colab_cli.find_cli(
            QgsApplication.qgisSettingsDirPath(),
            self.settings.value(SETTINGS + "cli_exe", "", type=str),
        )
        self.cli_state = {"checked": False, "signed": False, "balance": ""}
        self.run_dir = ""
        self._last_result = None
        self._result_layers = []
        self._script_name = ""
        self._t0 = 0.0
        self._step_state = {k: ("wait", "") for k, _ in STEPS}
        self._code_timer = QTimer(self)
        self._code_timer.setSingleShot(True)
        self._code_timer.setInterval(450)
        self._code_timer.timeout.connect(self._sync_params_from_code)
        self.motion = Motion(self, self.settings.value(SETTINGS + "animations", True, type=bool))
        self._intro_done = False
        self._was_ready = None
        self._ready_key = None
        self._migrate_saved_model()
        self._build()
        self._load_initial_ai_key()
        self._load_client()
        self._fill_scripts()
        self._apply_job_mode()
        self.refresh_layers()
        self.retranslate()
        prj = QgsProject.instance()
        prj.layersAdded.connect(self.refresh_layers)
        prj.layersRemoved.connect(self.refresh_layers)
        self.check_cli()

    def _migrate_saved_model(self):
        saved = self.settings.value(SETTINGS + "gemini_model", prompt_builder.DEFAULT_GEMINI_MODEL, type=str)
        if not saved or saved in prompt_builder.DEPRECATED_MODELS:
            self.settings.setValue(SETTINGS + "gemini_model", prompt_builder.DEFAULT_GEMINI_MODEL)

    def _ai_key_file(self):
        return os.path.join(profile_dir(), "gemini_key.dat")

    def _save_ai_key(self, key):
        """Protected file instead of the plain-text QGIS settings; the old plain copy is removed."""
        try:
            secret_store.save(self._ai_key_file(), key)
        except OSError as err:
            self.log(f"The Gemini key is used now but could not be stored safely, so it was not saved: {err}")
        self.settings.remove(SETTINGS + "gemini_api_key")
        self.settings.sync()

    def _load_initial_ai_key(self):
        saved_key = secret_store.load(self._ai_key_file()).strip()
        old_key = self.settings.value(SETTINGS + "gemini_api_key", "", type=str).strip()
        if old_key:                            # versions before 0.7.2 kept it readable in the QGIS settings
            saved_key = saved_key or old_key
            self._save_ai_key(saved_key)
        if not saved_key:
            env_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
            if env_key:
                saved_key = env_key
                self._ai_from_env = True
        self.ai_key_edit.blockSignals(True)
        self.ai_key_edit.setText(saved_key)
        self.ai_key_edit.blockSignals(False)

    # ------------------------------------------------------------------ text
    def t(self, key, **kw):
        s = TEXT[self.lang].get(key, TEXT["en"].get(key, key))
        return s.format(**kw) if kw else s

    def _toggle_language(self):
        self.lang = "tr" if self.lang == "en" else "en"
        self.settings.setValue(SETTINGS + "lang", self.lang)
        self.retranslate()

    def retranslate(self):
        t = self.t
        self.lbl_sub.setText(t("subtitle"))
        self.btn_lang.setText(t("lang"))
        self.lbl_account.setText(t("account"))
        self.btn_more.setToolTip(t("more"))
        self.act_conn_cli.setText(t("m_conn_cli"))
        self.act_conn_oauth.setText(t("m_conn_oauth"))
        self.act_cli_exe.setText(t("m_cli_exe"))
        self.act_client.setText(t("m_client"))
        self.act_client_def.setText(t("m_client_def"))
        self.lbl_sec_colab.setText(t("sec_colab"))
        self.lbl_sec_ai.setText(t("sec_ai"))
        self.ai_key_edit.setPlaceholderText(t("ai_key_ph"))
        self.btn_ai_key.setText(t("ai_get_key"))
        self.btn_ai_clear.setText(t("ai_clear"))
        self.lbl_ai_model.setText(t("ai_model"))
        self.lbl_step1.setText(t("step1"))
        self.btn_mode_prompt.setText(t("mode_prompt"))
        self.btn_mode_preset.setText(t("mode_preset"))
        self.prompt_edit.setPlaceholderText(t("prompt_ph"))
        for key, b in self.example_buttons:
            b.setText(t(key))
        self.btn_open.setText(t("own_py"))
        self.btn_open.setToolTip(t("open_py_tip"))
        self.btn_code.setText(t("hide_code") if self.btn_code.isChecked() else t("show_code"))
        self.btn_save.setText(t("save_code"))
        self.code_edit.setToolTip(t("code_tip"))
        self.lbl_step2.setText(t("step2"))
        self.btn_sample.setText(t("mk_sample"))
        self.only_selected.setText(t("only_sel"))
        self.to_5253.setText(t("to5253"))
        self.to_5253.setToolTip(t("to5253_tip"))
        self.chk_anim.setText(t("anim"))
        self.lbl_step3.setText(t("machine"))
        self.lbl_gpu_model.setText(t("gpu_model"))
        self.lbl_resample.setText(t("resample"))
        for i, key in enumerate(("r_near", "r_bilinear", "r_cubic")):
            self.resample_combo.setItemText(i, t(key))
        for key, b in self.machine_buttons.items():
            b.setText(f"{t('m_' + key)}\n{t('m_' + key + '_s')}")
        self.lbl_step4.setText(t("step4"))
        self.btn_run.setText(t("run"))
        self.btn_cancel.setText(t("cancel"))
        self.lbl_result.setText(t("result"))
        self.btn_zoom.setText(t("zoom"))
        self.btn_folder.setText(t("open_folder"))
        self.btn_details.setText(t("details_hide") if self.btn_details.isChecked() else t("details_show"))
        self.lbl_prog.setText(t("progress"))
        for key, _ in STEPS:
            self.step_widgets[key][1].setText(t("s_" + key))
            self._paint_step(key)
        self.log_edit.setPlaceholderText(t("log_ph"))
        self.lbl_adv.setText(t("adv").upper())
        self.btn_adv.setText(t("adv_open") if self.btn_adv.isChecked() else t("adv_closed"))
        self.btn_results.setText(t("results"))
        self.btn_howto.setText(t("howto"))
        if self.task is None and self.prompt_task is None:
            self.lbl_status.setText("")
        self.refresh_account()
        self._refresh_clean_label()
        idx = self.script_combo.currentIndex()
        self.script_combo.blockSignals(True)
        for i in range(self.script_combo.count()):
            self.script_combo.setItemText(i, self.script_combo.itemData(i).text("name", self.lang))
        self.script_combo.setCurrentIndex(idx)
        self.script_combo.blockSignals(False)
        s = self.current_script()
        if s is not None:
            self._show_script_info(s)
        self._update_prompt_feedback()
        self.refresh_layers()
        if self._last_result is not None:
            self._show_result(*self._last_result)
        self._step_pills()

    def _step_pills(self):
        """'1 · CONNECT GOOGLE' -> an orange number badge followed by the title."""
        for lbl in self.findChildren(QLabel):
            if lbl.property("class") != "qcStep":
                continue
            txt = lbl.text()
            raw = lbl.property("qcRaw") if txt.startswith("<span") else txt
            m = re.match(r"^\s*(\d+)\s*·\s*(.+)$", raw or "")
            if not m:
                lbl.setTextFormat(Qt.TextFormat.PlainText)
                continue
            lbl.setProperty("qcRaw", raw)
            lbl.setTextFormat(Qt.TextFormat.RichText)
            lbl.setText(f'<span style="background-color:#FF8A1E; color:#1A0F02;">&nbsp;{m.group(1)}&nbsp;</span>'
                        f'&nbsp;&nbsp;{html.escape(m.group(2))}')

    # ------------------------------------------------------------------ motion
    def showEvent(self, event):
        super().showEvent(event)
        if not self._intro_done:
            self._intro_done = True
            QTimer.singleShot(0, self._play_intro)
        elif self.motion.enabled:              # opened again later: only the logo plays
            self.logo.play()

    def _intro_widgets(self):
        out = []
        for i in range(self._root.count()):
            item = self._root.itemAt(i)
            if item.widget() is not None:
                out.append(item.widget())
            elif item.layout() is not None:
                lay = item.layout()
                out.extend(lay.itemAt(j).widget() for j in range(lay.count()) if lay.itemAt(j).widget())
        return out

    def _play_intro(self):
        self.motion.intro(self._intro_widgets(), logo=self.logo, bar=self.accent)
        if not self.readiness()[0]:
            QTimer.singleShot(900, lambda: self.motion.glow(self.btn_run))

    def on_toggle_animations(self, on):
        self.settings.setValue(SETTINGS + "animations", on)
        self.motion.enabled = on
        if not on:
            self.motion.stop_all()
            self.logo.stop()
            self.accent.loop(False)
            for key, _ in STEPS:
                self._paint_step(key)
            self.refresh_account()
        elif self.task is not None or self.prompt_task is not None:
            self.accent.loop(True)

    # ------------------------------------------------------------------ UI helpers
    def _card(self, parent):
        card = QFrame(parent)
        card.setProperty("class", "qcCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(11, 9, 11, 10)
        lay.setSpacing(7)
        step = QLabel(card)
        step.setProperty("class", "qcStep")
        lay.addWidget(step)
        rule = QFrame(card)
        rule.setProperty("class", "qcRule")
        lay.addWidget(rule)
        return card, lay, step

    def _hint(self, parent):
        lbl = QLabel(parent)
        lbl.setProperty("class", "qcHint")
        lbl.setWordWrap(True)
        return lbl

    def _link(self, parent, slot):
        b = QPushButton(parent)
        b.setObjectName("qcLink")
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(slot)
        return b

    def _build(self):
        main = QWidget()
        main.setObjectName("qcMain")
        main.setStyleSheet(QSS)
        outer = QVBoxLayout(main)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(main)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self.setWidget(main)
        root = QVBoxLayout(body)
        self._root = root
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        # header
        header = QFrame(body)
        header.setObjectName("qcHeader")
        hv = QVBoxLayout(header)
        hv.setContentsMargins(0, 0, 0, 0)
        hv.setSpacing(0)
        hl = QHBoxLayout()
        hl.setContentsMargins(10, 8, 10, 7)
        hl.setSpacing(8)
        hv.addLayout(hl)
        bar_row = QHBoxLayout()
        bar_row.setContentsMargins(12, 0, 12, 0)
        self.accent = AccentBar(header)
        bar_row.addWidget(self.accent)
        hv.addLayout(bar_row)
        hv.addSpacing(1)
        self.logo = LogoMark(os.path.join(PLUGIN_DIR, "icons"), 88, header)
        self.logo.setToolTip("QColab")
        hl.addWidget(self.logo)
        hl.addSpacing(4)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        title = QLabel("QCOLAB", header)
        title.setStyleSheet("font-family: 'Segoe UI Variable Display', 'Segoe UI'; font-size: 14px;"
                            " font-weight: 700; letter-spacing: 1px; color: #F2EDE3;")
        self.lbl_sub = QLabel(header)
        self.lbl_sub.setWordWrap(True)         # wraps in a narrow panel instead of pushing it wider
        self.lbl_sub.setStyleSheet("font-size: 10px; color: #A79D8B;")
        titles.addWidget(title)
        titles.addWidget(self.lbl_sub)
        hl.addLayout(titles, 1)
        ver = QLabel(f"v{VERSION}", header)
        ver.setStyleSheet("color: #A79D8B; font-family: Consolas; font-size: 10px;")
        hl.addWidget(ver)
        self.btn_lang = QPushButton(header)
        self.btn_lang.setObjectName("qcLang")
        self.btn_lang.setFixedWidth(32)
        self.btn_lang.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lang.clicked.connect(self._toggle_language)
        hl.addWidget(self.btn_lang)
        root.addWidget(header)

        # 1 setup card (auto-open until connected, auto-collapses to 1-line summary when ready)
        card, lay, self.lbl_account = self._card(body)
        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        self.lbl_acc_dot = QLabel("●", card)
        self.lbl_acc_dot.setFixedWidth(12)
        self.lbl_summary = QLabel(card)
        self.lbl_summary.setWordWrap(True)
        self.btn_setup_toggle = QPushButton(card)
        self.btn_setup_toggle.setCheckable(True)
        self.btn_setup_toggle.setChecked(True)
        self.btn_setup_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_setup_toggle.clicked.connect(self._on_setup_toggle)
        self.btn_more = QPushButton(card)
        self.btn_more.setIcon(QgsApplication.getThemeIcon("/mActionOptions.svg"))
        self.btn_more.setFixedWidth(30)
        menu = QMenu(self.btn_more)
        menu.setStyleSheet(QSS)
        self.act_conn_cli = menu.addAction("", lambda: self.set_connection("cli"))
        self.act_conn_oauth = menu.addAction("", lambda: self.set_connection("oauth"))
        for a in (self.act_conn_cli, self.act_conn_oauth):
            a.setCheckable(True)
        menu.addSeparator()
        self.act_cli_exe = menu.addAction("", self.on_cli_exe)
        self.act_client = menu.addAction("", self.on_client_file)
        self.act_client_def = menu.addAction("", self.on_client_default)
        self.btn_more.setMenu(menu)
        top_row.addWidget(self.lbl_acc_dot, 0, Qt.AlignmentFlag.AlignTop)
        top_row.addWidget(self.lbl_summary, 1)
        top_row.addWidget(self.btn_setup_toggle)
        top_row.addWidget(self.btn_more)
        lay.addLayout(top_row)

        # collapsible guided setup drawer
        self.setup_drawer = QWidget(card)
        sdl = QVBoxLayout(self.setup_drawer)
        sdl.setContentsMargins(0, 2, 0, 0)
        sdl.setSpacing(7)

        # A. Google Colab box
        box_a = QFrame(self.setup_drawer)
        box_a.setProperty("class", "qcSubBox")
        bal = QVBoxLayout(box_a)
        bal.setContentsMargins(9, 8, 9, 8)
        bal.setSpacing(5)
        self.lbl_sec_colab = QLabel(box_a)
        self.lbl_sec_colab.setStyleSheet("color: #EADFCB; font-weight: 700; font-size: 10px;")
        self.lbl_acc = self._hint(box_a)
        self.btn_account = QPushButton(box_a)
        self.btn_account.setObjectName("qcAction")
        self.btn_account.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_account.clicked.connect(self.on_account)
        bal.addWidget(self.lbl_sec_colab)
        bal.addWidget(self.lbl_acc)
        bal.addWidget(self.btn_account)
        sdl.addWidget(box_a)

        # B. Gemini AI key box (right here in Step 1, never hidden!)
        box_b = QFrame(self.setup_drawer)
        box_b.setProperty("class", "qcSubBox")
        bbl = QVBoxLayout(box_b)
        bbl.setContentsMargins(9, 8, 9, 8)
        bbl.setSpacing(5)
        b_head = QHBoxLayout()
        b_head.setSpacing(6)
        self.lbl_sec_ai = QLabel(box_b)
        self.lbl_sec_ai.setWordWrap(True)
        self.lbl_sec_ai.setStyleSheet("color: #EADFCB; font-weight: 700; font-size: 10px;")
        self.btn_ai_key = self._link(box_b, lambda: QDesktopServices.openUrl(QUrl(AI_STUDIO_URL)))
        b_head.addWidget(self.lbl_sec_ai, 1)
        b_head.addWidget(self.btn_ai_key)
        bbl.addLayout(b_head)
        self.lbl_ai_status = self._hint(box_b)
        bbl.addWidget(self.lbl_ai_status)
        ai_row = QHBoxLayout()
        ai_row.setSpacing(5)
        self.ai_key_edit = QLineEdit(box_b)
        self.ai_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.ai_key_edit.returnPressed.connect(self.on_connect_ai)
        self.btn_ai_connect = QPushButton(box_b)
        self.btn_ai_connect.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ai_connect.clicked.connect(self.on_connect_ai)
        self.btn_ai_clear = self._link(box_b, self.on_clear_ai)
        ai_row.addWidget(self.ai_key_edit, 1)
        ai_row.addWidget(self.btn_ai_connect)
        ai_row.addWidget(self.btn_ai_clear)
        bbl.addLayout(ai_row)
        sdl.addWidget(box_b)

        lay.addWidget(self.setup_drawer)
        root.addWidget(card)

        # 2 what should Colab do? (Write a request | Ready-made jobs)
        card, lay, self.lbl_step1 = self._card(body)
        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        self.mode_group = QButtonGroup(card)
        self.mode_group.setExclusive(True)
        self.btn_mode_prompt = QPushButton(card)
        self.btn_mode_preset = QPushButton(card)
        for btn, mode in ((self.btn_mode_prompt, "prompt"), (self.btn_mode_preset, "preset")):
            btn.setProperty("class", "qcChoice")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setChecked(self.job_mode == mode)
            btn.clicked.connect(lambda _=False, m=mode: self.set_job_mode(m))
            self.mode_group.addButton(btn)
            mode_row.addWidget(btn)
        lay.addLayout(mode_row)

        # 2a prompt pane
        self.prompt_pane = QWidget(card)
        pl = QVBoxLayout(self.prompt_pane)
        pl.setContentsMargins(0, 2, 0, 0)
        pl.setSpacing(6)
        self.prompt_edit = QPlainTextEdit(self.prompt_pane)
        self.prompt_edit.setObjectName("qcPrompt")
        self.prompt_edit.setFixedHeight(62)
        self.prompt_edit.textChanged.connect(self._on_prompt_changed)
        pl.addWidget(self.prompt_edit)

        chips = QGridLayout()
        chips.setHorizontalSpacing(5)
        chips.setVerticalSpacing(5)
        self.example_buttons = []
        for idx, (key, en_txt, tr_txt) in enumerate(QUICK_EXAMPLES):
            b = QPushButton(self.prompt_pane)
            b.setProperty("class", "qcChip")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, e=en_txt, r=tr_txt: self._fill_example(e, r))
            chips.addWidget(b, idx // 3, idx % 3)
            self.example_buttons.append((key, b))
        pl.addLayout(chips)

        self.lbl_prompt_info = self._hint(self.prompt_pane)
        pl.addWidget(self.lbl_prompt_info)
        lay.addWidget(self.prompt_pane)

        # 2b preset pane
        self.preset_pane = QWidget(card)
        rl = QVBoxLayout(self.preset_pane)
        rl.setContentsMargins(0, 2, 0, 0)
        rl.setSpacing(6)
        self.script_combo = QComboBox(self.preset_pane)
        self.script_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.script_combo.setMinimumHeight(28)
        self.script_combo.currentIndexChanged.connect(self.on_script_changed)
        rl.addWidget(self.script_combo)
        self.lbl_about = self._hint(self.preset_pane)
        rl.addWidget(self.lbl_about)
        self.lbl_needs = QLabel(self.preset_pane)
        self.lbl_needs.setWordWrap(True)
        self.lbl_needs.setStyleSheet("color: #EADFCB; font-size: 10px;")
        rl.addWidget(self.lbl_needs)
        self.params_box = QWidget(self.preset_pane)
        self.params_form = QFormLayout(self.params_box)
        self.params_form.setContentsMargins(0, 2, 0, 0)
        self.params_form.setSpacing(6)
        self.params_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        rl.addWidget(self.params_box)
        lay.addWidget(self.preset_pane)
        root.addWidget(card)

        # 3 layers
        card, lay, self.lbl_step2 = self._card(body)
        self.lbl_hint_layers = self._hint(card)
        lay.addWidget(self.lbl_hint_layers)
        self.layer_list = QListWidget(card)
        self.layer_list.setWordWrap(True)
        self.layer_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.layer_list.setMaximumHeight(100)
        self.layer_list.itemChanged.connect(lambda *_: self.update_ready())
        lay.addWidget(self.layer_list)
        self.btn_sample = self._link(card, self.on_make_sample_layer)
        self.btn_sample.setVisible(False)
        lay.addWidget(self.btn_sample, 0, Qt.AlignmentFlag.AlignLeft)
        root.addWidget(card)
        self.layers_card = card

        # 4 run
        card, lay, self.lbl_step4 = self._card(body)
        self.btn_run = QPushButton(card)
        self.btn_run.setObjectName("qcPrimary")
        self.btn_run.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_run.clicked.connect(self.on_run)
        lay.addWidget(self.btn_run)
        self.lbl_ready = QLabel(card)
        self.lbl_ready.setWordWrap(True)
        lay.addWidget(self.lbl_ready)
        self.progress = QProgressBar(card)
        self.progress.setFixedHeight(6)
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 100)
        self.progress.setVisible(False)
        lay.addWidget(self.progress)
        row = QHBoxLayout()
        self.lbl_status = QLabel(card)
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setStyleSheet("color: #EADFCB; font-size: 10px;")
        self.btn_cancel = self._link(card, self.on_cancel)
        self.btn_cancel.setVisible(False)
        row.addWidget(self.lbl_status, 1)
        row.addWidget(self.btn_cancel)
        lay.addLayout(row)
        root.addWidget(card)

        # result (shown after a run)
        card, lay, self.lbl_result = self._card(body)
        self.lbl_res_head = QLabel(card)
        self.lbl_res_head.setObjectName("qcResultHead")
        self.lbl_res_head.setWordWrap(True)
        lay.addWidget(self.lbl_res_head)
        self.lbl_res_text = QLabel(card)
        self.lbl_res_text.setWordWrap(True)
        self.lbl_res_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.lbl_res_text)
        self.res_report = QPlainTextEdit(card)
        self.res_report.setReadOnly(True)
        self.res_report.setMinimumHeight(110)
        self.res_report.setVisible(False)
        lay.addWidget(self.res_report)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.btn_zoom = QPushButton(card)
        self.btn_zoom.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom.clicked.connect(self.on_zoom)
        self.btn_folder = QPushButton(card)
        self.btn_folder.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_folder.clicked.connect(self.on_open_results)
        row.addWidget(self.btn_zoom)
        row.addWidget(self.btn_folder)
        row.addStretch(1)
        lay.addLayout(row)
        self.btn_details = self._link(card, lambda: None)
        self.btn_details.setCheckable(True)
        self.btn_details.toggled.connect(self.on_toggle_details)
        lay.addWidget(self.btn_details, 0, Qt.AlignmentFlag.AlignLeft)
        root.addWidget(card)
        self.result_card = card
        self.result_card.setVisible(False)

        # progress (shown while busy or Details expanded)
        card, lay, self.lbl_prog = self._card(body)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(1, 1)
        self.step_widgets = {}
        for r, (key, _text) in enumerate(STEPS):
            mark, name, note = QLabel(card), QLabel(card), QLabel(card)
            mark.setFixedWidth(14)
            note.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            note.setStyleSheet("color: #A79D8B; font-family: Consolas; font-size: 10px;")
            grid.addWidget(mark, r, 0)
            grid.addWidget(name, r, 1)
            grid.addWidget(note, r, 2)
            self.step_widgets[key] = (mark, name, note)
        lay.addLayout(grid)
        self.log_edit = QPlainTextEdit(card)
        self.log_edit.setReadOnly(True)
        self.log_edit.setMinimumHeight(130)
        self.log_edit.setVisible(False)
        lay.addWidget(self.log_edit)
        root.addWidget(card)
        self.progress_card = card
        self.progress_card.setVisible(False)

        # advanced (collapsed by default)
        self.btn_adv = self._link(body, lambda: None)
        self.btn_adv.setCheckable(True)
        self.btn_adv.toggled.connect(self.on_toggle_advanced)
        root.addWidget(self.btn_adv, 0, Qt.AlignmentFlag.AlignLeft)
        card, lay, self.lbl_adv = self._card(body)

        self.lbl_step3 = QLabel(card)
        self.lbl_step3.setStyleSheet("color: #EADFCB; font-weight: 600;")
        lay.addWidget(self.lbl_step3)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.machine_group = QButtonGroup(card)
        self.machine_group.setExclusive(True)
        self.machine_buttons = {}
        saved = self.settings.value(SETTINGS + "machine", "auto", type=str)
        for key in MACHINE_KEYS:
            b = QPushButton(card)
            b.setProperty("class", "qcChoice")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setMinimumHeight(40)
            b.setChecked(key == saved)
            b.clicked.connect(lambda _=False, k=key: self._on_machine_picked(k))
            self.machine_group.addButton(b)
            self.machine_buttons[key] = b
            row.addWidget(b)
        if saved not in MACHINE_KEYS:
            self.machine_buttons["auto"].setChecked(True)
        lay.addLayout(row)

        opt_form = QFormLayout()
        opt_form.setContentsMargins(0, 2, 0, 2)
        opt_form.setSpacing(6)
        opt_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.lbl_gpu_model = QLabel(card)
        self.lbl_gpu_model.setStyleSheet("color: #A79D8B; font-size: 10px;")
        self.gpu_combo = QComboBox(card)
        for g in GPU_TYPES:
            self.gpu_combo.addItem(g, g)
        saved_gpu = self.settings.value(SETTINGS + "gpu_type", "T4", type=str)
        gidx = self.gpu_combo.findData(saved_gpu)
        if gidx >= 0:
            self.gpu_combo.setCurrentIndex(gidx)
        self.gpu_combo.currentIndexChanged.connect(
            lambda *_: self.settings.setValue(SETTINGS + "gpu_type", self.gpu_combo.currentData())
        )
        self.lbl_resample = QLabel(card)
        self.lbl_resample.setStyleSheet("color: #A79D8B; font-size: 10px;")
        self.resample_combo = QComboBox(card)
        for alg in job.RESAMPLE_MODES:
            self.resample_combo.addItem(alg, alg)
        saved_res = self.settings.value(SETTINGS + "resample_alg", "near", type=str)
        ridx = self.resample_combo.findData(saved_res)
        if ridx >= 0:
            self.resample_combo.setCurrentIndex(ridx)
        self.resample_combo.currentIndexChanged.connect(
            lambda *_: self.settings.setValue(SETTINGS + "resample_alg", self.resample_combo.currentData())
        )
        self.lbl_ai_model = QLabel(card)
        self.lbl_ai_model.setStyleSheet("color: #A79D8B; font-size: 10px;")
        self.ai_model_combo = QComboBox(card)
        self.ai_model_combo.setEditable(True)
        for m in GEMINI_MODELS:
            self.ai_model_combo.addItem(m, m)
        saved_m = self.settings.value(SETTINGS + "gemini_model", prompt_builder.DEFAULT_GEMINI_MODEL, type=str)
        self._select_ai_model(saved_m)
        self.ai_model_combo.currentTextChanged.connect(self._on_ai_model_changed)
        opt_form.addRow(self.lbl_gpu_model, self.gpu_combo)
        opt_form.addRow(self.lbl_resample, self.resample_combo)
        opt_form.addRow(self.lbl_ai_model, self.ai_model_combo)
        lay.addLayout(opt_form)

        self.only_selected = QCheckBox(card)
        self.to_5253 = QCheckBox(card)
        self.to_5253.setChecked(self.settings.value(SETTINGS + "to_5253", True, type=bool))
        self.to_5253.toggled.connect(lambda v: self.settings.setValue(SETTINGS + "to_5253", v))
        lay.addWidget(self.only_selected)
        lay.addWidget(self.to_5253)
        self.chk_anim = QCheckBox(card)
        self.chk_anim.setChecked(self.motion.enabled)
        self.chk_anim.toggled.connect(self.on_toggle_animations)
        lay.addWidget(self.chk_anim)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.btn_open = self._link(card, self.on_open_script)
        self.btn_code = self._link(card, lambda: None)
        self.btn_code.setCheckable(True)
        self.btn_code.toggled.connect(self.on_toggle_code)
        self.btn_save = self._link(card, self.on_save_code)
        row.addWidget(self.btn_open)
        row.addWidget(self.btn_code)
        row.addWidget(self.btn_save)
        row.addStretch(1)
        lay.addLayout(row)

        self.btn_clean = self._link(card, self.on_clean_runs)
        lay.addWidget(self.btn_clean, 0, Qt.AlignmentFlag.AlignLeft)

        self.code_edit = QPlainTextEdit(card)
        self.code_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.code_edit.setMinimumHeight(220)
        self.code_edit.setVisible(False)
        self.code_edit.textChanged.connect(self._code_timer.start)
        lay.addWidget(self.code_edit)
        root.addWidget(card)
        self.adv_card = card
        self.adv_card.setVisible(False)

        root.addStretch(1)
        row = QHBoxLayout()
        self.btn_results = self._link(body, self.on_open_all_results)
        self.btn_howto = QPushButton(body)
        self.btn_howto.setObjectName("qcHelp")
        self.btn_howto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_howto.clicked.connect(self.open_how_it_works)
        row.addWidget(self.btn_results)
        row.addStretch(1)
        row.addWidget(self.btn_howto)
        root.addLayout(row)

    # ------------------------------------------------------------------ AI key & model
    def _select_ai_model(self, model_name):
        model_name = (model_name or prompt_builder.DEFAULT_GEMINI_MODEL).strip()
        self.ai_model_combo.blockSignals(True)
        idx = self.ai_model_combo.findText(model_name)
        if idx < 0:
            self.ai_model_combo.insertItem(0, model_name, model_name)
            idx = 0
        self.ai_model_combo.setCurrentIndex(idx)
        self.ai_model_combo.blockSignals(False)
        self.settings.setValue(SETTINGS + "gemini_model", model_name)

    def _on_ai_model_changed(self, text):
        text = text.strip()
        if text:
            self.settings.setValue(SETTINGS + "gemini_model", text)
            self.refresh_account()
            self._update_prompt_feedback()

    def _current_ai_model(self):
        m = self.ai_model_combo.currentText().strip()
        if not m or m in prompt_builder.DEPRECATED_MODELS:
            return prompt_builder.DEFAULT_GEMINI_MODEL
        return m

    def _has_gemini_key(self):
        return bool(self.ai_key_edit.text().strip())

    def on_connect_ai(self):
        key = self.ai_key_edit.text().strip()
        if not key:
            QDesktopServices.openUrl(QUrl(AI_STUDIO_URL))
            return
        if self.ai_check_task is not None:
            return
        self._ai_error = ""
        self._ai_from_env = False
        self._save_ai_key(key)
        task = VerifyGeminiTask(key, preferred=self._current_ai_model())
        self.ai_check_task = task

        def _done():
            if self.ai_check_task is task:
                self.ai_check_task = None
            if task.error:
                self._ai_error = task.error
                self.log(task.error)
                self._bar_warning(task.error)
            else:
                self._ai_error = ""
                if task.available:
                    self.ai_model_combo.blockSignals(True)
                    self.ai_model_combo.clear()
                    for m in task.available[:8]:
                        self.ai_model_combo.addItem(m, m)
                    self.ai_model_combo.blockSignals(False)
                self._select_ai_model(task.model or prompt_builder.DEFAULT_GEMINI_MODEL)
                msg = self.t("ai_ok_msg", model=self._current_ai_model())
                self.log(msg)
                self._bar(msg, Qgis.MessageLevel.Success)
            self.refresh_account()
            self._update_prompt_feedback()

        task.taskCompleted.connect(_done)
        task.taskTerminated.connect(_done)
        QgsApplication.taskManager().addTask(task)
        self.refresh_account()

    def on_clear_ai(self):
        self.ai_key_edit.clear()
        self.settings.remove(SETTINGS + "gemini_api_key")
        secret_store.delete(self._ai_key_file())
        self._ai_from_env = False
        self._ai_error = ""
        self.refresh_account()
        self._update_prompt_feedback()

    # ------------------------------------------------------------------ mode & prompt
    def _on_setup_toggle(self, checked):
        self._setup_user_toggled = True
        self.setup_drawer.setVisible(checked)
        self.btn_setup_toggle.setText(self.t("setup_open") if checked else self.t("setup_closed"))

    def open_setup(self, focus_ai=False):
        self._setup_user_toggled = True
        self.btn_setup_toggle.setChecked(True)
        self.setup_drawer.setVisible(True)
        self.btn_setup_toggle.setText(self.t("setup_open"))
        if focus_ai:
            self.ai_key_edit.setFocus()

    def set_job_mode(self, mode):
        if mode not in ("prompt", "preset"):
            return
        self.job_mode = mode
        self.settings.setValue(SETTINGS + "job_mode", mode)
        self._apply_job_mode()
        self.refresh_layers()
        self.update_ready()

    def _apply_job_mode(self):
        is_prompt = self.job_mode == "prompt"
        self.btn_mode_prompt.setChecked(is_prompt)
        self.btn_mode_preset.setChecked(not is_prompt)
        self.prompt_pane.setVisible(is_prompt)
        self.preset_pane.setVisible(not is_prompt)

    def _fill_example(self, en_txt, tr_txt):
        self.prompt_edit.setPlainText(tr_txt if self.lang == "tr" else en_txt)
        self.prompt_edit.setFocus()

    def _on_machine_picked(self, key):
        self.settings.setValue(SETTINGS + "machine", key)

    def _on_prompt_changed(self):
        self._auto_tick_mentioned_layer()
        self._update_prompt_feedback()
        if self.job_mode == "prompt":
            local = prompt_builder.translate_locally(self.prompt_edit.toPlainText(), self.chosen_layers())
            none_needed = local is not None and local.input_kind == "none"
            self.layer_list.setVisible(not none_needed)
            self.lbl_hint_layers.setText(self.t("hint_nolayer") if none_needed else self.t("hint_layers_prompt"))
        self.update_ready()

    def _auto_tick_mentioned_layer(self):
        if self.job_mode != "prompt":
            return
        text = self.prompt_edit.toPlainText().strip()
        if not text:
            return
        all_layers = [lyr for lyr in QgsProject.instance().mapLayers().values() if job.layer_kind(lyr)]
        matched = prompt_builder.match_layers_in_prompt(text, all_layers)
        if not matched:
            return
        matched_ids = {lyr.id() for lyr in matched}
        self.layer_list.blockSignals(True)
        for i in range(self.layer_list.count()):
            item = self.layer_list.item(i)
            lid = item.data(Qt.ItemDataRole.UserRole)
            if item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                item.setCheckState(Qt.CheckState.Checked if lid in matched_ids else Qt.CheckState.Unchecked)
        self.layer_list.blockSignals(False)

    def _update_prompt_feedback(self):
        if not hasattr(self, "lbl_prompt_info"):
            return
        text = self.prompt_edit.toPlainText().strip()
        model = self._current_ai_model()
        if not text:
            self.lbl_prompt_info.setText(
                self.t("prompt_ai_on", model=model) if self._has_gemini_key() else self.t("prompt_ai_off")
            )
            self.lbl_prompt_info.setStyleSheet("color: #A79D8B; font-size: 10px;")
            return
        if self._has_gemini_key():
            self.lbl_prompt_info.setText(self.t("prompt_ai_on", model=model))
            self.lbl_prompt_info.setStyleSheet("color: #EADFCB; font-size: 10px;")
            return
        local = prompt_builder.translate_locally(text, self.chosen_layers())
        if local is not None:
            self.lbl_prompt_info.setText(self.t("prompt_matched", name=local.text("name", self.lang)))
            self.lbl_prompt_info.setStyleSheet("color: #EADFCB; font-size: 10px;")
        else:
            self.lbl_prompt_info.setText(self.t("prompt_need_ai"))
            self.lbl_prompt_info.setStyleSheet("color: #FFD24D; font-size: 10px;")

    def _sync_params_from_code(self):
        if self.job_mode != "preset" or not self.code_edit.isVisible():
            return
        base = self.current_script()
        s = scripts.Script(self.code_edit.toPlainText(), base.path if base else "")
        self._show_script_info(s)

    # ------------------------------------------------------------------ account & setup state
    def _load_client(self):
        custom = self.settings.value(SETTINGS + "client_file", "", type=str)
        try:
            client = google_auth.load_client(custom or None)
        except (OSError, ValueError, QColabError) as err:
            self.log(f"Could not read the OAuth client file: {err}")
            client = None
        self.auth = google_auth.GoogleAuth(self.token_path, client)
        if hasattr(self, "lbl_acc"):
            self.refresh_account()

    def _colab_connected(self):
        if self.connection == "cli":
            return bool(self.cli_exe and self.cli_state["checked"] and self.cli_state["signed"])
        return bool(self.auth is not None and self.auth.signed_in())

    def refresh_account(self):
        if self.auth is None or not hasattr(self, "act_conn_cli"):
            return
        QTimer.singleShot(0, self.update_ready)
        cli = self.connection == "cli"
        self.act_conn_cli.setChecked(cli)
        self.act_conn_oauth.setChecked(not cli)
        self.act_cli_exe.setVisible(cli)
        self.act_client.setVisible(not cli)
        self.act_client_def.setVisible(not cli)
        self.btn_account.setEnabled(True)

        # AI section status
        model = self._current_ai_model()
        ai_busy = self.ai_check_task is not None
        has_key = self._has_gemini_key()
        self.btn_ai_connect.setEnabled(not ai_busy)
        self.btn_ai_connect.setText(self.t("ai_checking") if ai_busy else self.t("ai_connect"))
        self.btn_ai_clear.setVisible(has_key and not ai_busy)
        if ai_busy:
            ai_sum = self.t("sum_ai_test")
            self.lbl_ai_status.setText(self.t("sum_ai_test"))
            self.lbl_ai_status.setStyleSheet("color: #FF8A1E; font-size: 10px;")
        elif self._ai_error:
            ai_sum = self.t("sum_ai_off")
            self.lbl_ai_status.setText(self._ai_error.splitlines()[0])
            self.lbl_ai_status.setStyleSheet("color: #E0775F; font-size: 10px;")
        elif has_key:
            ai_sum = self.t("sum_ai_ok", model=model)
            self.lbl_ai_status.setText(self.t("how_ai_env" if self._ai_from_env else "how_ai_ok", model=model))
            self.lbl_ai_status.setStyleSheet("color: #EADFCB; font-size: 10px;")
        else:
            ai_sum = self.t("sum_ai_off")
            self.lbl_ai_status.setText(self.t("how_ai_off"))
            self.lbl_ai_status.setStyleSheet("color: #A79D8B; font-size: 10px;")

        # Colab section status
        connected = False
        if self.signout_task is not None:
            dot, colab_sum, body_txt, btn_txt = "#FF8A1E", self.t("signing_out"), self.t("signing_out"), self.t("signout")
            self.btn_account.setEnabled(False)
        elif cli:
            st = self.cli_state
            busy = isinstance(self.cli_task, CliInstallTask)
            if busy:
                dot = "#FF8A1E"
                colab_sum = self.t("sum_colab_inst")
                body_txt = self.t("acc_installing")
                btn_txt = self.t("sum_colab_inst")
                self.btn_account.setEnabled(False)
            elif not self.cli_exe:
                dot = "#FFD24D"
                colab_sum = self.t("sum_colab_no")
                body_txt = self.t("how_colab_install")
                btn_txt = self.t("btn_auto_colab")
            elif self.signin_task is not None:
                dot = "#FF8A1E"
                colab_sum = self.t("acc_wait")
                body_txt = self.t("acc_wait")
                btn_txt = self.t("stopwait")
            elif not st["checked"]:
                dot = "#FF8A1E"
                colab_sum = self.t("sum_colab_wait")
                body_txt = self.t("sum_colab_wait")
                btn_txt = self.t("signin")
                self.btn_account.setEnabled(False)
            elif st["signed"]:
                connected = True
                units = self.t("units", n=st["balance"]) if st["balance"] else ""
                dot = "#6CC077"
                colab_sum = self.t("sum_colab_ok", units=units)
                body_txt = self.t("how_colab_ok", units=units)
                btn_txt = self.t("signout")
            else:
                dot = "#FFD24D"
                colab_sum = self.t("sum_colab_no")
                body_txt = self.t("how_colab_signin")
                btn_txt = self.t("signin")
        else:
            if self.auth.signed_in():
                connected = True
                dot = "#6CC077"
                who = self.auth.account() or "Google"
                colab_sum = self.t("sum_colab_ok", units=f" ({who})")
                body_txt = self.t("how_colab_ok", units=f" ({who})")
                btn_txt = self.t("signout")
            elif self.signin_task is not None:
                dot = "#FF8A1E"
                colab_sum = self.t("acc_wait")
                body_txt = self.t("acc_wait")
                btn_txt = self.t("stopwait")
            else:
                dot = "#FFD24D"
                colab_sum = self.t("sum_colab_no")
                body_txt = self.t("how_colab_signin")
                btn_txt = self.t("signin")

        waiting = dot == "#FF8A1E"
        if not waiting:
            self.motion.pulse(self.lbl_acc_dot, False)
        self.lbl_acc_dot.setStyleSheet(f"color: {dot}; font-size: 12px;")
        if waiting:
            self.motion.pulse(self.lbl_acc_dot, True, style="font-size: 12px;")
        self.lbl_summary.setText(f"{colab_sum}  ·  {ai_sum}")
        self.lbl_acc.setText(body_txt)
        self.btn_account.setText(btn_txt)
        self.btn_account.setObjectName("" if connected else "qcAction")
        self.btn_account.style().unpolish(self.btn_account)
        self.btn_account.style().polish(self.btn_account)

        # Auto-collapse setup drawer once Colab is connected (unless user explicitly toggled it)
        if not self._setup_user_toggled:
            show_drawer = not connected
            self.btn_setup_toggle.setChecked(show_drawer)
            self.motion.reveal(self.setup_drawer, show_drawer)
        self.btn_setup_toggle.setText(
            self.t("setup_open") if self.btn_setup_toggle.isChecked() else self.t("setup_closed")
        )

    def on_account(self):
        if self.signin_task is not None:
            self.signin_task.cancel()
            return
        if self.signout_task is not None:
            return
        if self.connection == "cli":
            if not self.cli_exe:
                self._auto_signin_after_install = True
                self.install_cli()
            elif self.cli_state["signed"]:
                self._start_sign_out("cli")
            else:
                self.sign_in()
            return
        if self.auth.signed_in():
            self._start_sign_out("oauth")
            return
        self.sign_in()

    def _start_sign_out(self, mode):
        if self.task is not None or self.prompt_task is not None:
            QMessageBox.information(self, "QColab", self.t("wait_run"))
            return
        cli_obj = colab_cli.ColabCli(self.cli_exe) if mode == "cli" and self.cli_exe else None
        task = SignOutTask(mode, cli=cli_obj, auth=self.auth)
        self.signout_task = task

        def done():
            if self.signout_task is task:
                self.signout_task = None
            if mode == "cli":
                self.cli_state.update(signed=False, balance="")
                self.log("Signed out of the Colab CLI on this computer.")
            else:
                self.log("Signed out. The Google permission was withdrawn.")
            if task.error:
                self.log(f"Sign-out note: {task.error}")
            self._setup_user_toggled = False
            self.refresh_account()

        task.taskCompleted.connect(done)
        task.taskTerminated.connect(done)
        QgsApplication.taskManager().addTask(task)
        self.refresh_account()

    def sign_in(self):
        if self.connection == "cli":
            if not self.cli_exe:
                self._auto_signin_after_install = True
                self.install_cli()
                return
            self.signin_task = CliSignInTask(colab_cli.ColabCli(self.cli_exe))
            self.signin_task.open_url.connect(self._open_browser)
            self.signin_task.need_code.connect(self._ask_code)
            self.signin_task.taskCompleted.connect(self._signin_done)
            self.signin_task.taskTerminated.connect(self._signin_done)
            QgsApplication.taskManager().addTask(self.signin_task)
            self.refresh_account()
            return
        if not self.auth.client:
            box = QMessageBox(self)
            box.setWindowTitle("QColab")
            box.setIcon(QMessageBox.Icon.Information)
            box.setText(self.t("no_client_t"))
            box.setInformativeText(self.t("no_client_i"))
            load = box.addButton(self.t("load_client"), QMessageBox.ButtonRole.AcceptRole)
            box.addButton(QMessageBox.StandardButton.Close)
            box.exec()
            if box.clickedButton() is load:
                self.on_client_file()
            return
        self.signin_task = SignInTask(self.auth)
        self.signin_task.open_url.connect(self._open_browser)
        self.signin_task.taskCompleted.connect(self._signin_done)
        self.signin_task.taskTerminated.connect(self._signin_done)
        QgsApplication.taskManager().addTask(self.signin_task)
        self.refresh_account()

    def _open_browser(self, url):
        self.log("Your browser opened Google's sign-in page. Choose your account and allow Colab access.")
        QDesktopServices.openUrl(QUrl(url))

    def _ask_code(self, _url):
        task = self.signin_task
        code, ok = QInputDialog.getText(self, self.t("code_title"), self.t("code_text"))
        if task is not None:
            task.give_code(code.strip() if ok else "")

    def _signin_done(self):
        task, self.signin_task = self.signin_task, None
        if isinstance(task, CliSignInTask):
            if task.error:
                self.log(task.error)
                self._bar_warning(task.error)
            else:
                self.log("Connected to Google Colab through the Colab CLI.")
                self._bar("Connected to Google Colab.", Qgis.MessageLevel.Success)
                self._setup_user_toggled = False
            self.check_cli()
            return
        if task is not None and task.error:
            self.log(task.error)
            self._bar_warning(task.error)
        elif self.auth.signed_in():
            self.log(f"Connected to Google Colab as {self.auth.account() or 'your account'}.")
            self._bar("Connected to Google Colab.", Qgis.MessageLevel.Success)
            self._setup_user_toggled = False
        self.refresh_account()

    # -- Colab CLI
    def set_connection(self, mode):
        if self.task is not None or self.prompt_task is not None:
            QMessageBox.information(self, "QColab", self.t("wait_run"))
            self.refresh_account()
            return
        self.connection = mode
        self.settings.setValue(SETTINGS + "connection", mode)
        self._setup_user_toggled = False
        self.refresh_account()
        if mode == "cli":
            self.check_cli()

    def check_cli(self):
        if self.connection != "cli" or not self.cli_exe or self.cli_task is not None:
            self.refresh_account()
            return
        if not self.cli_state["signed"]:
            self.cli_state["checked"] = False
        task = CliStatusTask(colab_cli.ColabCli(self.cli_exe))
        self.cli_task = task

        def done():
            if self.cli_task is task:
                self.cli_task = None
            self.cli_state.update(checked=True, signed=task.signed_in, balance=task.balance)
            if task.error:
                self.log(task.error)
            self.refresh_account()

        task.taskCompleted.connect(done)
        task.taskTerminated.connect(done)
        QgsApplication.taskManager().addTask(task)
        self.refresh_account()

    def install_cli(self):
        if self.cli_task is not None:
            return
        task = CliInstallTask(QgsApplication.qgisSettingsDirPath())
        self.cli_task = task
        task.log.connect(self.log)

        def done():
            self.cli_task = None
            auto_sign = self._auto_signin_after_install
            self._auto_signin_after_install = False
            if task.exe:
                self.cli_exe = task.exe
                self.cli_state["checked"] = True
                if auto_sign:
                    self.log("Colab CLI installed. Opening Google sign-in automatically...")
                    self.sign_in()
                else:
                    self.log("The Colab CLI is ready. Now sign in with Google.")
                    self.check_cli()
            else:
                self.log(task.error or "Installing the Colab CLI stopped.")
                self._bar_warning(task.error or "Installing the Colab CLI stopped.")
                self.refresh_account()

        task.taskCompleted.connect(done)
        task.taskTerminated.connect(done)
        QgsApplication.taskManager().addTask(task)
        self.refresh_account()

    def on_cli_exe(self):
        path, _ = QFileDialog.getOpenFileName(self, "colab.exe", "", "colab (colab.exe colab)")
        if not path:
            return
        self.settings.setValue(SETTINGS + "cli_exe", path)
        self.cli_exe = path
        self.check_cli()

    # -- QColab's own sign-in
    def on_client_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Google OAuth client file (Desktop app)", "", "JSON (*.json)")
        if not path:
            return
        try:
            if google_auth.load_client(path) is None:
                raise QColabError("The file could not be read.")
        except (OSError, ValueError, QColabError) as err:
            QMessageBox.warning(self, "QColab", f"This is not a usable OAuth client file:\n{err}")
            return
        os.makedirs(profile_dir(), exist_ok=True)
        target = os.path.join(profile_dir(), "oauth_client.json")
        shutil.copyfile(path, target)
        self.settings.setValue(SETTINGS + "client_file", target)
        if self.auth.signed_in():
            self.auth.sign_out()
        self._load_client()
        self.log("Your own OAuth client file is used from now on. Sign in again.")

    def on_client_default(self):
        self.settings.remove(SETTINGS + "client_file")
        if self.auth.signed_in():
            self.auth.sign_out()
        self._load_client()
        self.log("The OAuth client that comes with QColab is used." if self.auth.client
                 else "QColab does not come with an OAuth client yet; load your own client file.")

    # ------------------------------------------------------------------ script
    def _fill_scripts(self):
        self.script_combo.blockSignals(True)
        self.script_combo.clear()
        for s in self.scripts:
            self.script_combo.addItem(s.text("name", self.lang), s)
        self.script_combo.blockSignals(False)
        if self.scripts:
            self.on_script_changed(0)

    def current_script(self):
        return self.script_combo.currentData()

    def on_script_changed(self, _index):
        s = self.current_script()
        if s is None:
            return
        self.code_edit.blockSignals(True)
        self.code_edit.setPlainText(s.code)
        self.code_edit.blockSignals(False)
        self.param_edits = {}
        self._show_script_info(s)
        self.refresh_layers()

    def _kind_text(self, s):
        return self.t("k_" + s.input_kind) if s.input_kind in ("none", "vector", "raster", "any", "pair") else s.input_kind

    def _show_script_info(self, s):
        t = self.t
        kind = self._kind_text(s)
        if s.input_kind != "none" and s.many_inputs:
            kind = t("k_many", kind=kind)
        extra = t("installs", pkgs=" ".join(s.pip)) if s.pip else ""
        self.lbl_about.setText(s.text("about", self.lang))
        res = s.text("result", self.lang)
        badge = t("needs", kind=kind, gpu=t("gpu_yes") if s.gpu else t("gpu_no"), extra=extra)
        self.lbl_needs.setText(f"{badge}  ·  → {res}" if res else badge)
        old = {k: (w.isChecked() if isinstance(w, QCheckBox) else w.text()) for k, (_p, w) in self.param_edits.items()}
        same = sorted(old) == sorted(p.key for p in s.params)
        while self.params_form.rowCount():
            self.params_form.removeRow(0)
        self.param_edits = {}
        for p in s.params:
            if p.kind == "bool":
                w = QCheckBox(p.text(self.lang))
                w.setChecked(old[p.key] if same else p.convert(p.default))
                self.params_form.addRow(w)
                self.param_edits[p.key] = (p, w)
                continue
            w = QLineEdit(old[p.key] if same else p.default)
            lbl = QLabel(p.text(self.lang))
            lbl.setWordWrap(True)
            lbl.setStyleSheet("color: #EADFCB;")
            self.params_form.addRow(lbl, w)
            self.param_edits[p.key] = (p, w)
        self.params_box.setVisible(bool(s.params))

    def on_open_script(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open a Python script", "", "Python (*.py)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as fh:
                s = scripts.Script(fh.read(), path)
        except (OSError, UnicodeDecodeError) as err:
            QMessageBox.warning(self, "QColab", f"Could not read the file:\n{err}")
            return
        self.scripts.append(s)
        self.script_combo.addItem(s.text("name", self.lang), s)
        self.set_job_mode("preset")
        self.script_combo.setCurrentIndex(self.script_combo.count() - 1)
        self.btn_adv.setChecked(True)
        self.btn_code.setChecked(True)

    def on_toggle_code(self, show):
        self.code_edit.setVisible(show)
        self.btn_code.setText(self.t("hide_code") if show else self.t("show_code"))

    def on_toggle_advanced(self, show):
        self.motion.reveal(self.adv_card, show)
        self.btn_adv.setText(self.t("adv_open") if show else self.t("adv_closed"))
        if show:
            self._refresh_clean_label()

    def on_toggle_details(self, show):
        self.log_edit.setVisible(show)
        self.motion.reveal(self.progress_card, show or self.task is not None)
        self.btn_details.setText(self.t("details_hide") if show else self.t("details_show"))

    def open_how_it_works(self):
        url = QUrl.fromLocalFile(HOWTO_PAGE) if os.path.isfile(HOWTO_PAGE) else QUrl(DOCS_URL)
        if url.isLocalFile():
            url.setQuery("lang=" + self.lang)
        QDesktopServices.openUrl(url)

    def on_save_code(self):
        s = self.current_script()
        name = job.safe_name(s.name if s else "script") + ".py"
        path, _ = QFileDialog.getSaveFileName(self, "Save the script", name, "Python (*.py)")
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self.code_edit.toPlainText())

    def _refresh_clean_label(self):
        if not hasattr(self, "btn_clean"):
            return
        _, total = job.runs_disk_usage(os.path.join(profile_dir(), "runs"))
        self.btn_clean.setText(self.t("clean_runs", mb=total / 1e6))

    def on_clean_runs(self):
        removed, freed = job.cleanup_runs(os.path.join(profile_dir(), "runs"), keep=3)
        self._refresh_clean_label()
        msg = self.t("clean_done", n=removed, mb=freed / 1e6) if removed else self.t("clean_none")
        self.log(msg)
        self._bar(msg, Qgis.MessageLevel.Info)

    # ------------------------------------------------------------------ layers
    def refresh_layers(self, *_):
        """List layers usable by the active mode/job; auto-tick the obvious one."""
        is_prompt = self.job_mode == "prompt"
        s = None if is_prompt else self.current_script()
        need = "any" if is_prompt else (s.input_kind if s is not None else "any")
        checked = {self.layer_list.item(i).data(Qt.ItemDataRole.UserRole)
                   for i in range(self.layer_list.count())
                   if self.layer_list.item(i).checkState() == Qt.CheckState.Checked}
        self.layer_list.blockSignals(True)
        self.layer_list.clear()
        fit = []
        for layer in QgsProject.instance().mapLayers().values():
            kind = job.layer_kind(layer)
            if not kind or (need in ("vector", "raster") and kind != need):
                continue
            fit.append(layer)
            item = QListWidgetItem(layer.name())
            item.setIcon(QgsApplication.getThemeIcon("/mIconVector.svg" if kind == "vector" else "/mIconRaster.svg"))
            item.setToolTip(f"{kind} · {layer.crs().authid()}")
            item.setData(Qt.ItemDataRole.UserRole, layer.id())
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if layer.id() in checked else Qt.CheckState.Unchecked)
            self.layer_list.addItem(item)
        if need == "pair":
            for kind in ("raster", "vector"):      # tick the only image / the only vector layer
                same = [lyr for lyr in fit if job.layer_kind(lyr) == kind]
                if len(same) == 1:
                    self.layer_list.item(fit.index(same[0])).setCheckState(Qt.CheckState.Checked)
        elif fit and not any(lyr.id() in checked for lyr in fit):
            active = self.iface.activeLayer() if self.iface is not None else None
            pick = active.id() if active is not None and active in fit else (fit[0].id() if len(fit) == 1 else None)
            for i in range(self.layer_list.count()):
                if self.layer_list.item(i).data(Qt.ItemDataRole.UserRole) == pick:
                    self.layer_list.item(i).setCheckState(Qt.CheckState.Checked)
        kind_lbl = self.t("k_any") if is_prompt else (self._kind_text(s) if s is not None else self.t("k_any"))
        if not fit:
            item = QListWidgetItem(self.t("no_fit", kind=kind_lbl))
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.layer_list.addItem(item)
        self.layer_list.blockSignals(False)
        self.btn_sample.setVisible(need == "pair")
        if is_prompt:
            local = prompt_builder.translate_locally(self.prompt_edit.toPlainText(), self.chosen_layers())
            none_needed = local is not None and local.input_kind == "none"
            self.layer_list.setVisible(not none_needed)
            self.lbl_hint_layers.setText(self.t("hint_nolayer") if none_needed else self.t("hint_layers_prompt"))
        else:
            none_needed = s is not None and s.input_kind == "none"
            self.layer_list.setVisible(not none_needed)
            self.lbl_hint_layers.setText(self.t("hint_nolayer") if none_needed else self.t("hint_pair")
                                         if need == "pair" else
                                         self.t("hint_layers_many" if s is not None and s.many_inputs else "hint_layers",
                                                kind=kind_lbl))
        self.update_ready()

    def on_make_sample_layer(self):
        """Save an empty polygon layer with a 'class' column, add it and start drawing."""
        start = os.path.join(QgsProject.instance().homePath() or os.path.expanduser("~"), "samples.gpkg")
        path, _ = QFileDialog.getSaveFileName(self, self.t("mk_title"), start, "GeoPackage (*.gpkg)")
        if not path:
            return
        try:
            layer = job.create_sample_layer(path)
        except QColabError as err:
            QMessageBox.warning(self, "QColab", self.t("mk_err", err=err))
            return
        QgsProject.instance().addMapLayer(layer)
        for i in range(self.layer_list.count()):       # this is the vector layer to send, not another one
            item = self.layer_list.item(i)
            lyr = QgsProject.instance().mapLayer(item.data(Qt.ItemDataRole.UserRole) or "")
            if job.layer_kind(lyr) == "vector":
                item.setCheckState(Qt.CheckState.Checked if lyr.id() == layer.id() else Qt.CheckState.Unchecked)
        layer.startEditing()
        if self.iface is not None:
            self.iface.setActiveLayer(layer)
        QMessageBox.information(self, "QColab", self.t("mk_help"))
        if self.iface is not None:
            self.iface.actionAddFeature().trigger()

    def readiness(self):
        """('', '') when the run can start, otherwise (text key of the missing step, layer kind)."""
        if self.connection == "cli":
            if not self.cli_exe:
                return "r_install", ""
            if not self.cli_state["checked"]:
                return "r_checking", ""
            if not self.cli_state["signed"]:
                return "r_signin", ""
        elif self.auth is None or not self.auth.signed_in():
            return "r_signin", ""
        if self.job_mode == "prompt":
            text = self.prompt_edit.toPlainText().strip()
            if not text:
                return "r_prompt", ""
            local = prompt_builder.translate_locally(text, self.chosen_layers())
            if local is not None and local.input_kind != "none":
                kinds = [job.layer_kind(lyr) for lyr in self.chosen_layers()]
                if not kinds:
                    return "r_layer", self._kind_text(local)
            return "", ""
        s = self.current_script()
        if s is None or s.input_kind == "none":
            return "", ""
        kinds = [job.layer_kind(lyr) for lyr in self.chosen_layers()]
        kind = self._kind_text(s)
        if s.input_kind == "pair":
            for k in ("raster", "vector"):
                if k not in kinds:
                    return "r_layer", self.t("k_" + k)
            return ("r_pair", "") if len(kinds) != 2 else ("", "")
        if not kinds:
            return "r_layer", kind
        if not s.many_inputs and len(kinds) > 1:
            return "r_one", kind
        if s.input_kind in ("vector", "raster") and any(k != s.input_kind for k in kinds):
            return "r_wrong", kind
        return "", ""

    def update_ready(self):
        if not hasattr(self, "lbl_ready"):
            return
        key, kind = self.readiness()
        busy = self.task is not None or self.prompt_task is not None
        self.btn_run.setEnabled(not key and not busy)
        self.lbl_ready.setVisible(not busy)
        self.lbl_ready.setText(self.t(key or "r_ok", kind=kind))
        ready = not key and not busy
        if self._ready_key is not None and key != self._ready_key and not busy:
            self.motion.fade_in(self.lbl_ready, ms=260)
        if ready and self._was_ready is False and self._intro_done:
            self.motion.glow(self.btn_run)
        self._was_ready, self._ready_key = ready, key
        self.lbl_ready.setStyleSheet("color: #6CC077; font-size: 11px;" if not key
                                     else "color: #FFD24D; font-size: 11px; font-weight: 600;")

    def chosen_layers(self):
        out = []
        for i in range(self.layer_list.count()):
            item = self.layer_list.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                layer = QgsProject.instance().mapLayer(item.data(Qt.ItemDataRole.UserRole))
                if layer is not None:
                    out.append(layer)
        return out

    # ------------------------------------------------------------------ run
    def log(self, text):
        self.log_edit.appendPlainText(text)
        bar = self.log_edit.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _bar(self, text, level):
        if self.iface is not None:
            self.iface.messageBar().pushMessage("QColab", text, level, 8)

    def _bar_warning(self, text):
        self._bar(text.splitlines()[0], Qgis.MessageLevel.Warning)

    def _paint_step(self, key):
        state, note = self._step_state[key]
        mark, name, label = self.step_widgets[key]
        sym, color = STATE_MARK[state]
        if state != "active":
            self.motion.pulse(mark, False)
        if mark.text() != sym and state == "done":
            self.motion.fade_in(mark, ms=300)
        mark.setText(sym)
        mark.setStyleSheet(f"color: {color}; font-weight: 700;")
        if state == "active":
            self.motion.pulse(mark, True)
        name.setStyleSheet("color: #FFFFFF; font-weight: 700;" if state == "active"
                           else ("color: #6B665C;" if state == "wait" else "color: #F2EDE3;"))
        label.setText(self.t("working") if state == "active" else note)

    def on_stage(self, key, state, note):
        self._step_state[key] = (state, note)
        self._paint_step(key)

    def _reset_steps(self):
        for key, _ in STEPS:
            self.on_stage(key, "wait", "")

    def _collect_params(self):
        values = {}
        for key, (p, w) in self.param_edits.items():
            if isinstance(w, QCheckBox):
                values[key] = w.isChecked()
                continue
            try:
                values[key] = p.convert(w.text())
            except ValueError:
                raise QColabError(f"'{p.label}' needs a {'whole number' if p.kind == 'int' else 'number'}.")
        return values

    def machine_mode(self):
        for key, b in self.machine_buttons.items():
            if b.isChecked():
                return key
        return "auto"

    def on_run(self):
        if self.task is not None or self.prompt_task is not None:
            return
        if not self._colab_connected():
            self.open_setup()
            if QMessageBox.question(self, "QColab", self.t("ask_signin")) == QMessageBox.StandardButton.Yes:
                self.on_account()
            return

        if self.job_mode == "prompt":
            self._run_from_prompt()
            return

        base = self.current_script()
        code = self.code_edit.toPlainText()
        script = scripts.Script(code, base.path if base else "")
        try:
            params = self._collect_params()
        except QColabError as err:
            QMessageBox.warning(self, "QColab", str(err))
            return
        self._launch_colab_job(script, code, params, self.chosen_layers())

    def _run_from_prompt(self):
        prompt = self.prompt_edit.toPlainText().strip()
        if not prompt:
            QMessageBox.warning(self, "QColab", self.t("r_prompt"))
            return
        self._auto_tick_mentioned_layer()
        layers = self.chosen_layers()
        api_key = self.ai_key_edit.text().strip()
        if api_key:
            if not self._ai_from_env:          # a key from the environment stays there
                self._save_ai_key(api_key)
            schemas = prompt_builder.describe_layers(layers)
            model = self._current_ai_model()
            self.log_edit.clear()
            self.result_card.setVisible(False)
            self._last_result = None
            self.log(f"Asking Gemini ({model}) to write Python code for: {prompt}")
            task = PromptCodeTask(prompt, schemas, api_key, model=model)
            task.log.connect(self.log)
            self.prompt_task = task
            self._set_running(True, status_key="status_gen")

            def _done():
                if self.prompt_task is task:
                    self.prompt_task = None
                if task.script is None:
                    # Graceful fallback: if Gemini is temporarily overloaded (503/429) and the
                    # request matches a built-in GIS command, run locally-built script on Colab!
                    if task.transient_busy:
                        fallback = prompt_builder.translate_locally(prompt, layers)
                        if fallback is not None:
                            self.log(f"{task.error}\nUsing QColab's built-in translator ('{fallback.name}') instead...")
                            self.code_edit.blockSignals(True)
                            self.code_edit.setPlainText(fallback.code)
                            self.code_edit.blockSignals(False)
                            params = {p.key: p.convert(p.default) for p in fallback.params}
                            self._launch_colab_job(fallback, fallback.code, params, layers, keep_log=True)
                            return
                    self._set_running(False)
                    err = task.error or "Gemini could not generate a script."
                    self.log(err)
                    why = "f_cancel" if "cancel" in err.lower() else "f_other"
                    self._show_result("fail", {"why": why, "error": err})
                    self._bar_warning(err)
                    return
                if task.used_model and task.used_model != model:
                    self._select_ai_model(task.used_model)
                    self.log(f"Switched automatically to available model: {task.used_model}")
                    self.refresh_account()
                self.code_edit.blockSignals(True)
                self.code_edit.setPlainText(task.script.code)
                self.code_edit.blockSignals(False)
                self.log(f"Gemini generated '{task.script.name}'. Sending to Google Colab...")
                self._launch_colab_job(task.script, task.script.code, {}, layers, keep_log=True)

            task.taskCompleted.connect(_done)
            task.taskTerminated.connect(_done)
            QgsApplication.taskManager().addTask(task)
            return

        local = prompt_builder.translate_locally(prompt, layers)
        if local is None:
            self.open_setup(focus_ai=True)
            QMessageBox.information(self, self.t("ai_missing_title"), self.t("ai_missing_body"))
            return
        self.code_edit.blockSignals(True)
        self.code_edit.setPlainText(local.code)
        self.code_edit.blockSignals(False)
        params = {p.key: p.convert(p.default) for p in local.params}
        self._launch_colab_job(local, local.code, params, layers)

    def _launch_colab_job(self, script, code, params, layers, keep_log=False):
        problem = script.check_inputs([job.layer_kind(lyr) for lyr in layers]) or script.check_pip()
        if problem:
            self._set_running(False)
            QMessageBox.warning(self, "QColab", problem)
            return
        if script.input_kind == "none":
            layers = []
        elif script.input_kind == "pair":
            layers = sorted(layers, key=lambda lyr: job.layer_kind(lyr) != "raster")     # the image goes first
        if not keep_log:
            self.log_edit.clear()
        self.result_card.setVisible(False)
        self._last_result = None
        self._reset_steps()
        stamp = time.strftime("%Y%m%d_%H%M%S")
        self.run_dir = os.path.join(profile_dir(), "runs", f"{stamp}_{job.safe_name(script.name, 30)}")
        os.makedirs(self.run_dir, exist_ok=True)
        target = QgsCoordinateReferenceSystem("EPSG:5253") if self.to_5253.isChecked() else None
        resample = self.resample_combo.currentData() or "near"
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            job_id, job_zip = job.build_job(
                self.run_dir, script, code, params, layers, target,
                self.only_selected.isChecked(), self.log, resample_alg=resample,
            )
        except QColabError as err:
            self._set_running(False)
            QMessageBox.warning(self, "QColab", str(err))
            return
        finally:
            QApplication.restoreOverrideCursor()
        mode = self.machine_mode()
        want = {"gpu": "gpu", "cpu": "cpu"}.get(mode, "gpu-then-cpu" if script.gpu else "cpu")
        gpu_type = self.gpu_combo.currentData() or "T4"
        if self.connection == "cli":
            self.task = CliRunTask(colab_cli.ColabCli(self.cli_exe), job_id, job_zip, self.run_dir, want,
                                   gpu_type=gpu_type)
        else:
            self.task = RunTask(self.auth, job_id, job_zip, self.run_dir, want)
        self.task.stage.connect(self.on_stage)
        self.task.log.connect(self.log)
        self.task.progressChanged.connect(lambda v: self.progress.setValue(int(v)))
        self.task.taskCompleted.connect(self._run_done)
        self.task.taskTerminated.connect(self._run_done)
        self._script_name = script.text("name", self.lang)
        self._t0 = time.perf_counter()
        self._set_running(True)
        QgsApplication.taskManager().addTask(self.task)

    def _set_running(self, running, status_key="status_run"):
        self.btn_cancel.setVisible(running)
        self.progress.setVisible(running)
        self.progress.setValue(0)
        self.lbl_status.setText(self.t(status_key) if running else "")
        if self.motion.enabled:
            self.accent.loop(running)
        if running:
            self.motion.reveal(self.progress_card, self.task is not None)
        else:
            self.motion.reveal(self.progress_card, self.btn_details.isChecked())
        self.update_ready()

    def on_cancel(self):
        if self.prompt_task is not None:
            self.prompt_task.cancel()
        if self.task is not None:
            self.log("Cancelling... the Colab machine is stopped as soon as Colab answers.")
            self.task.cancel()

    def _run_done(self):
        task, self.task = self.task, None
        self._set_running(False)
        if task is None:
            return
        total = time.perf_counter() - self._t0
        self._result_layers = []
        if task.result_zip and os.path.isfile(task.result_zip):
            try:
                out_dir, files = job.unpack_result(task.result_zip, self.run_dir)
            except (OSError, ValueError, QColabError) as err:
                self.log(f"Could not open the result: {err}")
                self._show_result("fail", {"why": "f_other", "error": str(err)})
                return
            self.log(f"{len(files)} file(s) came back: {out_dir}")
            for f in files:
                self.log("  " + os.path.relpath(f, out_dir))
            group = f"QColab · {self._script_name} · {time.strftime('%H:%M')}"
            job.add_result_layers(files, group, self.log, self._result_layers)
            texts = []
            for f in files:
                if f.lower().endswith(TEXT_RESULT) and len(texts) < 3:
                    try:
                        with open(f, encoding="utf-8", errors="replace") as fh:
                            texts.append((os.path.relpath(f, out_dir), fh.read(6000)))
                    except OSError:
                        pass
            self.log(f"Finished on Colab ({task.machine}) in {total:.0f} s; "
                     f"{len(self._result_layers)} layer(s) added.")
            self._show_result("ok", {"secs": f"{total:.0f}", "machine": task.machine or "?", "group": group,
                                     "names": [lyr.name() for lyr in self._result_layers], "texts": texts,
                                     "files": len(files)})
            self._bar(self.t("res_ok", secs=f"{total:.0f}"), Qgis.MessageLevel.Success)
        else:
            err = task.error or "The run stopped."
            self.log(err)
            if task.error_detail:
                self.log("---- details ----\n" + task.error_detail)
            low = err.lower()
            why = ("f_cancel" if "cancel" in low else "f_signin" if "not signed in" in low
                   else "f_script" if "script stopped" in low
                   else "f_machine" if ("no machine" in low or "gave no machine" in low or "no free" in low)
                   else "f_other")
            self._show_result("fail", {"why": why, "error": err.splitlines()[0]})
            self._bar_warning(err)
        if self.connection == "cli":
            self.check_cli()
        self.refresh_account()
        self._refresh_clean_label()

    def _show_result(self, state, info):
        """Fill the Result box in the panel language (called again when the language changes)."""
        t = self.t
        fresh = self._last_result is None or self._last_result[1] is not info
        self._last_result = (state, info)
        was_hidden = self.result_card.isHidden()
        self.result_card.setVisible(True)
        self.res_report.setVisible(False)
        self.result_card.setProperty("state", state)
        self.result_card.style().unpolish(self.result_card)
        self.result_card.style().polish(self.result_card)
        if state == "ok":
            self.motion.count_up(self.lbl_res_head, t("res_ok"), info["secs"], animate=fresh)
            self.lbl_res_head.setStyleSheet("color: #6CC077;")
            lines = [t("res_ok_sub", machine=info["machine"])]
            if info["names"]:
                lines.append(t("res_layers", names=", ".join(info["names"]), group=info["group"]))
            if info["texts"]:
                lines.append(t("res_text"))
                self.res_report.setPlainText("\n\n".join(f"── {name} ──\n{body.rstrip()}"
                                                                                      for name, body in info["texts"]))
                self.res_report.setVisible(True)
            if not info["names"] and not info["texts"]:
                lines.append(t("res_none") if not info["files"] else t("res_text"))
            self.lbl_res_text.setText("\n\n".join(lines))
            self.btn_zoom.setVisible(bool(info["names"]))
            self.btn_folder.setVisible(True)
        else:
            self.motion.count_up(self.lbl_res_head, "{secs}", t("res_fail"), animate=False)
            self.lbl_res_head.setStyleSheet("color: #E0775F;")
            text = t(info["why"])
            if info.get("error") and info["why"] == "f_other":
                text += "\n\n" + info["error"]
            self.lbl_res_text.setText(text)
            self.btn_zoom.setVisible(False)
            self.btn_folder.setVisible(False)
            if info["why"] in ("f_script", "f_other") and not self.btn_details.isChecked():
                self.btn_details.setChecked(True)
        if fresh:
            if was_hidden:
                self.motion.fade_in(self.result_card, ms=380)
            if self.motion.enabled:
                self.accent.sweep(GREEN if state == "ok" else "#E0775F", ms=1100)
            if state != "ok":
                QTimer.singleShot(120, lambda: self.motion.shake(self.result_card))

    def on_zoom(self):
        layers = [lyr for lyr in self._result_layers if lyr is not None and lyr.isValid()]
        if not layers or self.iface is None:
            return
        canvas = self.iface.mapCanvas()
        extent = None
        for lyr in layers:
            ct = QgsCoordinateTransform(lyr.crs(), canvas.mapSettings().destinationCrs(), QgsProject.instance())
            try:
                box = ct.transformBoundingBox(lyr.extent())
            except QgsCsException as err:      # this layer cannot be shown in the map's CRS
                self.log(f"Could not zoom to '{lyr.name()}': {err}")
                continue
            if extent is None:
                extent = box
            else:
                extent.combineExtentWith(box)
        if extent is not None and not extent.isEmpty():
            extent.scale(1.1)
            canvas.setExtent(extent)
            canvas.refresh()

    def on_open_results(self):
        folder = os.path.join(profile_dir(), "runs")
        os.makedirs(folder, exist_ok=True)
        out = os.path.join(self.run_dir, "output") if self.run_dir else ""
        QDesktopServices.openUrl(QUrl.fromLocalFile(out if os.path.isdir(out) else
                                                    self.run_dir if os.path.isdir(self.run_dir) else folder))

    def on_open_all_results(self):
        folder = os.path.join(profile_dir(), "runs")
        os.makedirs(folder, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    # ------------------------------------------------------------------ cleanup
    def shutdown(self):
        self._code_timer.stop()
        self.motion.stop_all()
        self.accent.loop(False)
        prj = QgsProject.instance()
        for sig in (prj.layersAdded, prj.layersRemoved):
            try:
                sig.disconnect(self.refresh_layers)
            except (TypeError, RuntimeError):
                pass
        for t in (self.task, self.signin_task, self.signout_task, self.cli_task, self.prompt_task, self.ai_check_task):
            if t is not None:
                for sig in ("stage", "log", "open_url", "need_code", "progressChanged", "taskCompleted",
                            "taskTerminated"):
                    try:
                        getattr(t, sig).disconnect()
                    except (AttributeError, TypeError, RuntimeError):
                        pass
                t.cancel()
                if isinstance(t, CliSignInTask):
                    t.give_code("")
        self.task = self.signin_task = self.signout_task = self.cli_task = self.prompt_task = self.ai_check_task = None
