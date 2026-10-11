# Study Load Planner

ZH- és beadandóterhelés-tervező a Multi paradigmás programozási nyelvek tárgy Python-beadandójához.

## Cél

Tantárgyak, ZH-k és beadandók nyilvántartása, javasolt munkasorrend és heti terhelés megjelenítése. A rendszer a határidőkig szükséges munkaórákat összeveti a rendelkezésre álló tanulási kapacitással, és jelzi a kapacitáshiányt.

## Állapot

A helyi fejlesztői alap működik: FastAPI, Streamlit és Dockerben futó PostgreSQL. A frontend az API-n keresztül ellenőrzi a backend és az adatbázis elérhetőségét. A tantárgyak, feladatok és terhelésszámítás, valamint a karbantartó program még nincsenek megvalósítva.

- [Projektterv](PROJEKTTERV.md): funkciók, számítási szabály, adatmodell és megvalósítási sorrend.
- [Feladatkiírás](Python_Beadandó.pdf): a beadandó eredeti követelményei.

## Technológiák és környezet

Támogatott és ellenőrzött helyi környezet: macOS, Python **3.14.7**, mise és futó Docker Compose. A fejlesztői rendszerben csak az adatbázis fut konténerben; a backend és frontend a közös `.venv` környezetből indul. A teljes alkalmazás konténerizálása még nem készült el.

A Python-verziót a `mise.toml`, a telepített közvetlen és közvetett függőségek verzióit a `requirements.txt` rögzíti. A `requirements.in` a közvetlen függőségek listája, a későbbi tudatos verziófrissítéshez; normál telepítéshez a rögzített `requirements.txt` használandó. Az adatbázis képe `postgres:17.6-bookworm`.

## Első telepítés

A parancsokat a projekt gyökérmappájában futtasd. Legyen telepítve a mise és Docker, a Docker motor pedig fusson.

```bash
mise trust
mise install
mise run setup
```

A mise létrehozza a `.venv` környezetet. A setup telepíti a függőségeket és létrehoz egy Gitből kizárt `.env` fájlt egyedi helyi adatbázisjelszóval. Meglévő `.env` fájlt nem ír felül. A `DATABASE_URL` és a Compose PostgreSQL-beállításai egyezzenek; az automatikus setup ezt biztosítja.

PyCharmban a projekt Python-interpretere legyen a projektmappa **`.venv/bin/python`** fájlja. A csomagokat a virtuális környezetbe telepítjük; a FastAPI és Streamlit külön folyamatként fut.

Mise nélkül, telepített Python 3.14.7-tel:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/setup_local.py
```

## Indítás és leállítás

```bash
mise run start
```

Ez megvárja a PostgreSQL készenlétét, majd elindítja a backendet és a frontendet. A szkript egy példányban futhat. Nem hajt végre adatbáziscserét vagy törlést. A karbantartó ellenőrzés indítását annak megvalósítása után adjuk hozzá.

- Frontend: <http://127.0.0.1:8501>
- Backend interaktív API-dokumentáció: <http://127.0.0.1:8000/docs>
- PostgreSQL: `127.0.0.1:5433`, adatbázis és felhasználó a helyi `.env` szerint.

A `Ctrl+C` leállítja a backend és frontend folyamatát, valamint az adatbázis-konténert. Az adatbázis adatai megmaradnak a `study-load-planner_postgres_data` Docker-volume-ban.

Külön indításhoz, három terminálban:

```bash
mise run db:up
mise run backend
mise run frontend
```

A backend és frontend termináljában `Ctrl+C` a leállítás. Az adatbázis leállításához: `mise run db:down`. A `docker compose down` nem törli a volume-ot; a `down -v` viszont adatvesztést okozna. Meglévő adatvolume esetén a `.env` jelszó módosítása önmagában nem változtatja meg az adatbázis jelszavát.

Mise nélkül, aktivált virtuális környezetből ugyanazok a műveletek:

```bash
python start.py
# Vagy külön terminálokból:
docker compose up -d --wait
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
python -m streamlit run frontend/app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true
```

## Konfiguráció

A `.env.example` csak mintabeállításokat tartalmaz. A backend a `DATABASE_URL`, a frontend a `BACKEND_URL` és `HTTP_TIMEOUT_SECONDS` értékét olvassa. A PostgreSQL-beállítások és a helyi port a Compose számára a `.env` fájlban vannak. Környezeti változók felülírhatják a helyi konfigurációt. A backend címe és a kapcsolati titkok nem kerülnek a felületre vagy a naplóba.

## Jelenlegi végpontok és tesztek

- `GET /health`: backend elérhetősége.
- `GET /health/db`: SQLAlchemy-n keresztül végzett `SELECT 1` lekérdezés. Kapcsolati hibánál érthető, titokmentes 503 válasz.

Ezek infrastruktúra-végpontok, nem számítanak bele a beadandó három érdemi alkalmazási végpontjába. Az adatbázis-konténer első indítása létrehozza az adatbázist; alkalmazási táblák még nincsenek.

```bash
mise run test
# Vagy aktivált környezetből:
python -m pytest
```

A jelenlegi két teszt az adatbázis-állapotellenőrzést ellenőrzi elkülönített SQLite-adatbázissal, valamint a kapcsolati hibára adott biztonságos választ. Nem használják a fejlesztői PostgreSQL-t. A beadandó témaspecifikus és karbantartási egységtesztjei, valamint az alkalmazási adatút integrációs tesztje később készülnek el; a teljes előírt tesztminimum még nem teljesült.

A felhős telepítés, GitHub Actions és felhős adatbáziscsere még nincs megvalósítva.

Hivatalos források: [FastAPI](https://fastapi.tiangolo.com/tutorial/first-steps/), [Streamlit telepítés](https://docs.streamlit.io/get-started/installation/command-line), [mise Python-környezet](https://mise.jdx.dev/lang/python.html), [PostgreSQL Docker-image](https://hub.docker.com/_/postgres).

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

A téma kidolgozásához, a projekttervhez, a megfelelési listához, a tároló és fejlesztői környezet előkészítéséhez OpenAI Codex segítségét használtuk. A követelménylistát az eredeti PDF szövegével összevetve készítettük. A környezetet függőségellenőrzéssel, pytest-tesztekkel és élő helyi kapcsolatellenőrzéssel vizsgáltuk. A további AI-használatot és ellenőrzési módját a fejlesztés során dokumentáljuk; a működő kód megértése és tesztelése a megvalósítás része.
