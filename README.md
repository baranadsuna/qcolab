# QColab

<img src="docs/img/logo.png" alt="QCO logo" width="260">

Run Python work from QGIS on **your own Google Colab machine** and get the result back as layers.

```
your laptop (QGIS)                         Google Colab (your Google account)
1. Sign in with Google      ───────────►   through Google's Colab CLI
2. Layers + script          ───────────►   3. a Colab machine runs the script (GPU when needed)
5. New layers on the map    ◄───────────   4. files written to OUTPUT_DIR come back
```

![Buildings (orange) and the 50 m zones that came back from Colab (green)](docs/img/map_result.png)

## Install

QGIS 3.22 or newer (Qt5 and Qt6). Download the newest zip from [`releases/`](releases), then *Plugins → Manage and
Install Plugins → Install from ZIP*. Guide with pictures (EN/TR): <https://baranadsuna.github.io/qcolab/>

You need a Google account. Colab's usage limits and terms apply to that account. The layers you tick are sent to your
own Colab machine; if you use the optional Gemini key, your written request and the ticked layers' names, field names, geometry type, size
and CRS (not their features) are sent to Google's Gemini API. The key is stored encrypted on your computer (Windows) or
in a file only you can read (Linux, macOS).

## Folder layout

| Path | What |
|---|---|
| `src/qcolab/` | The plugin (copy this folder to the QGIS plugins folder) |
| `src/qcolab/core/colab_cli.py` | Google's Colab CLI: private install, sign-in, machines, files, code (default way) |
| `src/qcolab/core/google_auth.py` | QColab's own Google sign-in (OAuth 2.0, loopback + PKCE), second way |
| `src/qcolab/core/colab_api.py` | Colab API for the second way: machines, files, code |
| `src/qcolab/core/secret_store.py` | Protected storage of the user's own Gemini key and Google sign-in |
| `src/qcolab/core/job.py` | Packing layers into a job, the code that runs on Colab, opening results (+ `.qml` style, disk cleanup) |
| `src/qcolab/core/prompt_builder.py` | Plain-language EN/TR GIS command translator + optional Gemini API Python code generator |
| `src/qcolab/core/tasks.py` | Background tasks (sign-in, sign-out, Gemini code generation, Colab run with live log streaming) |
| `src/qcolab/dock.py` | The panel |
| `src/qcolab/web/how_it_works/` | The offline 'How it works' guide (EN/TR) opened from the panel; screenshots made by `tools/panel_run_shot.py` from a real run |
| `src/qcolab/scripts/` | Example scripts (`# @name`, `# @param` ... header lines) |
| `tests/test_offline.py` | Tests without a Google account |
| `tests/live_cli.py` | Test through the Colab CLI on a real Colab machine (uses compute units) |
| `tests/cli_install_check.py` | Installs the Colab CLI the way the panel does, into a given folder |
| `tests/live_colab.py` | Test of the second way on a real Colab machine (uses quota) |
| `releases/` | The last three packaged versions |

## Writing a script

```python
# @name   My analysis
# @about  What it does, in one or two sentences.
# @inputs vector          # none | vector | raster | any, add + for several layers
# @gpu    no              # yes = ask for a GPU machine first
# @pip    geopandas       # extra packages to install on Colab
# @param  distance 50 | Buffer distance (m)

import geopandas as gpd
gdf = gpd.read_file(INPUT)                       # INPUT, INPUTS, INPUT_NAMES, PARAMS, CRS, OUTPUT_DIR
gdf.buffer(PARAMS["distance"]).to_file(OUTPUT_DIR + "/out.gpkg")
```

## Connecting to Google Colab

**Colab CLI (default).** The panel's *Install Colab CLI* button makes a private Python environment
with QGIS's own Python in `<QGIS profile>/colab-cli` and installs Google's `google-colab-cli` there
(about 1 minute; nothing else on the computer changes). *Sign in with Google* opens Google's page;
the user pastes the code Google shows. Any Google account can sign in: the CLI uses Google's own
sign-in client, so the consent page says **Google Cloud SDK** and asks for Colab, Google Cloud,
Drive files opened by the app and the e-mail address. The CLI keeps the sign-in in the Windows
Credential Manager. SiteScan 3D uses the same copy and the same sign-in. Google lists the CLI for
Linux and macOS; QColab was tested with it on Windows 11.

**QColab's own sign-in (second way, `⋯` menu).** Needs one Google OAuth client (type *Desktop app*)
from a Google Cloud project with the **Colab API** enabled, at `src/qcolab/core/oauth_client.json`
or loaded from the menu. While the project's consent screen is in *Testing*, only its listed test
users (up to 100) can sign in.

## Tests

```powershell
& "C:\Program Files\QGIS 3.44.14\bin\python-qgis-ltr.bat" tests/test_offline.py
```

## Licence

GPL-3.0-or-later, see [LICENSE](LICENSE). Third-party notices: [src/qcolab/THIRD_PARTY_NOTICES.md](src/qcolab/THIRD_PARTY_NOTICES.md).
QColab is an independent project, not made or endorsed by Google.
