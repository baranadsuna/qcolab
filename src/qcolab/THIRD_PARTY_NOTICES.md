# Third-party notices

QColab bundles no third-party code. It uses only the Python standard library and the QGIS / GDAL
Python bindings on the user's computer. No source code from other QGIS plugins is copied. On the
user's request (a button in the panel) it downloads Google's Colab CLI from PyPI into a private
folder of the QGIS profile and runs it as a separate program.

| Component | Use | Licence / terms |
|---|---|---|
| Google Colab and the Colab API (`colaboratory.googleapis.com`) | Machines that run the user's scripts, in the user's own Google account | Google Terms of Service and Colab terms; usage limits of the user's Colab plan apply |
| Google Colab CLI (`google-colab-cli` 0.8.1, PyPI) and its dependencies | Installed on request into `<QGIS profile>/colab-cli` and started as a separate program for sign-in, machines, file transfer and running code; not bundled | Apache-2.0 (Google LLC); its dependencies carry their own licences |
| Google Cloud SDK OAuth client (used by the Colab CLI) | Sign-in through the CLI; scopes openid, e-mail, profile, cloud-platform, colaboratory, drive.file | Google Terms of Service, Google API Services User Data Policy |
| Google OAuth 2.0 | Sign-in; scope `https://www.googleapis.com/auth/colaboratory` plus `openid email` (to show which account is connected) | Google API Services User Data Policy |
| GeoPandas, rasterio, NumPy, scikit-learn, PyTorch | Imported or installed by the example scripts *on the Colab machine*, not on the user's computer | BSD-3-Clause (GeoPandas, rasterio, NumPy, scikit-learn), BSD-style (PyTorch) |
