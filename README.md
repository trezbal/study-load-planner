# Study Load Planner

ZH- és beadandóterhelés-tervező a Multi paradigmás programozási nyelvek tárgy Python-beadandójához.

## Cél

Tantárgyak, ZH-k és beadandók nyilvántartása, javasolt munkasorrend és heti terhelés megjelenítése. A rendszer a határidőkig szükséges munkaórákat összeveti a rendelkezésre álló tanulási kapacitással, és jelzi a kapacitáshiányt.

## Állapot

A projekt terve és mappaszerkezete elkészült; futtatható alkalmazás még nincs. A Python-fájlok egyelőre a későbbi megvalósítás helyét jelölik.

- [Projektterv](PROJEKTTERV.md): funkciók, számítási szabály, adatmodell és megvalósítási sorrend.
- [Feladatkiírás](Python_Beadandó.pdf): a beadandó eredeti követelményei.

## Tervezett technológiák

FastAPI-backend, Streamlit-frontend, SQLAlchemy ORM és pytest. A fejlesztői környezetet és parancsokat mise-konfiguráció fogja segíteni. A komponensek egy tárolóban, külön mappákban kapnak helyet.

A telepítési és futtatási útmutató, a rögzített verziók, a CI és a felhős karbantartás dokumentációja a megvalósítás során készül el.

## Mappaszerkezet

```text
backend/
    main.py           # FastAPI belépési pont
    database.py       # Adatbázis-kapcsolat és Session-kezelés
    api/              # API-végpontok
    services/         # Feldolgozási szabályok és szolgáltatások
    models/           # SQLAlchemy-modellek
    schemas/          # Pydantic-modellek
frontend/
    app.py            # Streamlit belépési pont
    api_client.py     # Backend HTTP-kliens
maintenance/
    __main__.py       # Külön karbantartó belépési pont
    providers/        # Felhőszolgáltatói API-kliensek
tests/
    unit/             # Egységtesztek
    integration/      # API- és adatbázis-integrációs tesztek
    fixtures/         # Rögzített tesztadatok
data/                 # Fiktív kezdőadatok
docs/                 # Dokumentált ellenőrzési eredmények
.github/workflows/    # GitHub Actions
```

Az üres mappákban található `.gitkeep` fájlok biztosítják, hogy a mappaszerkezet később bekerülhessen a Gitbe. A helyi `.venv` környezetet a környezet beállításakor hozzuk létre; azt a Git nem követi.

## AI-használat

A téma kidolgozásához, a projekttervhez, a megfelelési listához és a tároló előkészítéséhez OpenAI Codex segítségét használtuk. A követelménylistát az eredeti PDF szövegével összevetve készítettük. A további AI-használatot és ellenőrzési módját a fejlesztés során dokumentáljuk; a működő kód megértése és tesztelése a megvalósítás része.
