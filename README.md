# Study Load Planner

ZH- és beadandóterhelés-tervező a Multi paradigmás programozási nyelvek tárgy Python-beadandójához. A feladatok becsült munkaigényét összeveti a határidőkig rendelkezésre álló tanulási idővel.

## Funkciók és állapot

- **Tantárgyak:** felvitel, listázás és átnevezés.
- **Feladatok:** tantárgyhoz rendelt ZH vagy beadandó felvitele, listázása, hátralévő idejének és készültségének módosítása. A fontosság 1–5; készre jelöléskor a hátralévő idő nulla lesz.
- **Terheléstervezés:** kezdő dátum és napi tanulási keret alapján javasolt sorrend, határidőnkénti összesítés és diagram. A lejárt feladatok külön listába kerülnek.

Az alkalmazás helyben és a [felhőben](#felhős-telepítés) is elérhető. A frontend a Streamlit Community Cloudon, a backend és a PostgreSQL-adatbázis a Render frankfurti régiójában fut. A [2026. december 15-i felhős cserepróba](docs/csereproba.md) sikeresen lezárult. A [GitHub Actions](#tesztelés-és-ci) minden push után lefuttatja a teljes tesztcsomagot.

[Projektterv](PROJEKTTERV.md)

## Felépítés és adatforrás

Adatút: **Streamlit → FastAPI → szolgáltatásréteg → SQLAlchemy → PostgreSQL → API-válasz → Streamlit**. A frontend az API-t hívja; a számítás adatbázistól független függvényekben történik.

| Mappa | Szerep |
| --- | --- |
| `backend/` | API-végpontok, Pydantic-sémák, ORM-modellek és feldolgozás |
| `frontend/` | Háromoldalas Streamlit-felület, külön HTTP-klienssel |
| `maintenance/` | Időzített Render-ellenőrzés, írástiltás, adatmentés és helyi próbavisszaállítás |
| `tests/` | Közös pytest-tesztcsomag, rögzített tesztadatokkal |
| `docs/` | A felhős cserepróba eredménye és szűrt naplója |

A `Subject` a tantárgyakat, a `Task` a hozzájuk tartozó feladatokat tárolja idegen kulcsos kapcsolattal. Az API kérésenként külön SQLAlchemy-munkamenetet használ; a mentést commit, hibánál rollback követi. Az adatok saját felhasználói adatbevitelből származnak. A tesztadatok fiktívek, a bemutatóhoz a felületen is felvihetők.

## Terhelésszámítás

A bemenet a feladatlista, a referencia-dátum és egy pozitív, véges napi órakeret. A feladathoz nemnegatív hátralévő munkaidő tartozik.

1. A kész feladatok kimaradnak; a referencia-dátum előtti, befejezetlen feladatok külön lejárt listába kerülnek.
2. A többit határidő, csökkenő fontosság, majd növekvő azonosító szerint rendezzük.
3. Határidőnként összegezzük az addig esedékes munkát, és összevetjük az addigi tanulási kapacitással.
4. A hiány a szükséges és a rendelkezésre álló idő különbsége, legalább nulla.

A kezdőnap és a határidő napja is beleszámít, hétvégén is azonos napi kerettel. A `task_hours` az adott határidő feladataié, a `required_hours` az addig összesített munka. A lejárt feladatok egyik összegbe sem kerülnek. Az órákat `Decimal` típussal számoljuk, az adatbázis két tizedesjeggyel tárolja.

**Kézzel ellenőrizhető példa:** kezdőnap 2026-10-17, határidő 2026-10-21, napi keret 2 óra. Egy 6 órás beadandó és egy 7 órás ZH-felkészülés összesen 13 órát igényel; az 5 nap kapacitása 10 óra, tehát a hiány 3 óra. A felületen két ilyen feladat rögzítésével és e referencia-dátum megadásával reprodukálható.

Ez napi szintű kapacitásbecslés. Az órabecslések pontosságától függ; napi beosztás, naptár és százalékos haladásjelzés nem része a jelenlegi változatnak.

## Helyi telepítés és futtatás

Támogatott környezet: **macOS, Python 3.14.7, mise és futó Docker**. Csak az adatbázis fut konténerben (`postgres:17.6-bookworm`); a Python-komponensek közös `.venv` környezetet használnak. A Python-verziót a `mise.toml` és `.python-version`, a csomagverziókat a `requirements.txt` rögzíti. A `requirements.in` a közvetlen függőségek listája.

A projekt gyökeréből, első alkalommal:

```bash
mise trust
mise install
mise run setup
mise run db:up
mise run db:init
mise run start
```

A setup telepíti a függőségeket, és meglévő fájl felülírása nélkül készít helyi `.env`-et egyedi adatbázisjelszóval. A `db:init` a `backend.init_db` modult futtatja: létrehozza a hiányzó táblákat, megőrzi az adatokat. Meglévő táblaszerkezetet nem módosít; migrációs rendszer még nincs.

A további indításokhoz elég a `mise run start`. A `start.py` megvárja az adatbázist, majd elindítja a backendet és a frontendet. Ha van `.env.render` fájl vagy `RENDER_API_KEY` környezeti változó, külön folyamatban elindítja az [időzített ellenőrzést](#karbantartás) is. Az ellenőrző hibája esetén a helyi alkalmazás tovább működik. A `Ctrl+C` leállítja az elindított komponenseket, az adatok a `study-load-planner_postgres_data` Docker-volume-ban maradnak.

| Elérés | Helyi cím |
| --- | --- |
| Frontend | <http://127.0.0.1:8501> |
| API-dokumentáció | <http://127.0.0.1:8000/docs> |
| PostgreSQL | `127.0.0.1:5433` |

Külön indítás: `mise run db:up`, majd külön terminálokban `mise run backend` és `mise run frontend`. Leállításuk `Ctrl+C`, az adatbázisé `mise run db:down`. A `docker compose down -v` törölné a mentett adatokat.

Mise nélkül, telepített Python 3.14.7-tel:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/setup_local.py
docker compose up -d --wait
python -m backend.init_db
python start.py
```

PyCharmban a projekt interpretere a `.venv/bin/python` legyen.

## Konfiguráció és titkok

| Beállítás | Feladat |
| --- | --- |
| `DATABASE_URL` | A backend adatbázis-kapcsolata |
| `MAINTENANCE_MODE` | A backend írástiltása, alapértelmezésben `false` |
| `BACKEND_URL` | A frontend által hívott API címe |
| `HTTP_TIMEOUT_SECONDS` | A frontend HTTP-kéréseinek időkorlátja |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_PORT` | A helyi Docker-adatbázis beállításai |

A helyi `.env.example` és a felhős `.env.render.example` csak ártalmatlan mintát tartalmaz. A valódi `.env`, `.env.render` és `.streamlit/secrets.toml` Gitből kizárt. A felhőben a szolgáltató konfigurációját használjuk. A titkokat a felhasználó kézzel állítja be; nem kerülhetnek kódba, naplóba, felületre vagy AI-eszközhöz. A `.gitignore` önmagában nem korlátozza az AI olvasási jogosultságát.

## API

A kérés- és válaszmodelleket Pydantic-sémák írják le. A `/docs` interaktív felületén a teljes kérésformátum kipróbálható.

| Metódus | Útvonal | Művelet | Siker |
| --- | --- | --- | --- |
| GET | `/subjects` | Tantárgyak listája név szerint | 200 |
| POST | `/subjects` | Tantárgy létrehozása | 201 |
| PATCH | `/subjects/{subject_id}` | Tantárgy átnevezése | 200 |
| GET | `/tasks` | Feladatlista a tantárgyak nevével | 200 |
| POST | `/tasks` | Feladat felvétele létező tantárgyhoz | 201 |
| PATCH | `/tasks/{task_id}` | Hátralévő idő és/vagy készültség módosítása | 200 |
| POST | `/planning/analyze` | Terheléselemzés `reference_date` és `daily_capacity_hours` alapján | 200 |
| GET | `/health` | Backend elérhetősége | 200 |
| GET | `/health/db` | Adatbázis-kapcsolat ellenőrzése | 200 |

Hibás bemenetnél `422`, hiányzó rekordnál `404`, adatbázishibánál titokmentes `503` válasz érkezik. A tantárgynév szélső szóközeit levágjuk; a nevek és feladatcímek 1–200 karakteresek. A kész feladat ideje nulla, de nulla óra önmagában nem jelent kész állapotot. Az óraszámok a JSON-válaszokban szövegként szerepelnek.

A frontend kezeli az üres eredményt és a sikertelen kéréseket. A saját backendnaplók időponttal, szinttel és modulnévvel az `stderr` kimenetre kerülnek.

## Paradigmák és tervezési döntések

| Paradigma | Konkrét megvalósítás |
| --- | --- |
| Procedurális | Az [analyze_workload()](backend/services/planning.py) rendezésre, lejárt feladatok elkülönítésére és határidőnkénti kapacitásszámításra bontja a feldolgozást, segédfüggvényeket hívva. |
| Funkcionális | Az ugyanott található `order_tasks()` és `calculate_available_hours()` azonos bemenetből azonos eredményt ad, nem módosít bemenetet, és nem végez fájl-, hálózati vagy adatbázis-műveletet. |
| Objektumorientált | A [PlanningService.analyze()](backend/services/planning_service.py) a kapott Session segítségével betölti az ORM-adatokat, számítási bemenetté alakítja őket, és meghívja az elemzést. |

**Napi kapacitás az órarendi ütemezés helyett.** A cél a túlterhelés egyszerű jelzése, ezért a kezdőnapot és a határidőt is beszámító napi keretet választottuk. Az órára pontos beosztás több bemenetet és összetettebb modellt igényelne; a jelenlegi becslés nem kezeli például a reggeli ZH időpontját.

**Lejárt munka külön kezelése.** A lejárt feladatok későbbi terhelésbe görgetése félreérthető hiányt eredményezett. Külön listán láthatók, így az esedékes terhelés az aktuális határidőkről szól. A vállalt korlát, hogy a rendszer a lejárt munkát nem ütemezi át automatikusan.

## Tesztelés és CI

```bash
mise run test
# Vagy aktivált virtuális környezetből:
python -m pytest
```

A [tervezési egységtesztek](tests/unit/test_planning.py) rögzített dátumokkal, kézzel levezetett eredményekkel ellenőrzik a normál, határ- és hibás eseteket; több teszt paraméterezett. Az API-integrációs tesztek valódi API → service → SQLAlchemy → elkülönített SQLite-adatbázis útvonalat használnak, a választ és a mentett adatot is ellenőrzik. A sématesztek a validációt, a Streamlit AppTest-tesztek a felületet vizsgálják helyettesített HTTP-válaszokkal. A csomaghoz élő szerver, Docker vagy felhős titok nem szükséges.

A [Render-tesztek](tests/unit/test_render_status.py) helyettesített HTTP-válaszokkal ellenőrzik az átmeneti hibákat. Külön [egységteszt](tests/unit/test_render_create.py) igazolja, hogy félbeszakadt létrehozás után a program megkeresi a meglévő példányt, és nem küld újabb létrehozási kérést. A mentési tesztek a [hibás fájlok elutasítását](tests/unit/test_backup.py) és a [visszaállítást](tests/integration/test_backup_restore.py) vizsgálják.

A [vezérlő tesztje](tests/integration/test_controller.py) helyi SQLite-adatbázisokkal és szimulált HTTP-válaszokkal futtatja végig a cserét és a [megszakítás utáni folytatást](tests/integration/test_recovery.py). Külön is futtatható a `.venv/bin/python -m pytest -q tests/integration/test_controller.py` paranccsal.

### GitHub Actions és a hibajavítás igazolása

A [Python-tesztek munkafolyamat](.github/workflows/tests.yml) Ubuntu környezetben a [`.python-version`](.python-version) szerinti Pythont használja. Telepíti a [rögzített függőségeket](requirements.txt), majd a helyi teszteléssel megegyező `python -m pytest` parancsot futtatja. A tesztek maguk hozzák létre az elkülönített SQLite-adatbázisokat.

A próbát a felhős telepítéshez nem kapcsolt `ci-demo` ágon végeztük. A hibás változat nem került a `main` ágra vagy az éles alkalmazásba.

| GitHub Actions-futás | Változtatás és eredmény |
| --- | --- |
| [Sikertelen futás · `78ab177`](https://github.com/trezbal/study-load-planner/actions/runs/49525521443) | A [`calculate_available_hours()`](backend/services/planning.py#L96) függvényből szándékosan kivettük a `+ 1` tagot. A számítás így egy nappal kevesebb tanulási időt adott, amit a [meglévő teszt](tests/unit/test_planning.py#L87-L97) jelzett. |
| [Sikeres futás · `db8696d`](https://github.com/trezbal/study-load-planner/actions/runs/49526225523) | Visszaállítottuk a `(deadline - reference_date).days + 1` kifejezést. A kezdőnap és a határidő napja is beleszámít a keretbe. A teljes tesztcsomag a tesztek módosítása vagy kihagyása nélkül sikeresen lefutott. |

A teszt egyik esetében 2026. október 17-től 21-ig napi 1,5 óra áll rendelkezésre. A két dátum különbsége 4 nap, így a hibás kód 6 órát számolt. Mindkét szélső napot beleszámítva 5 nap áll rendelkezésre, vagyis a helyes eredmény **7,5 óra**.

## Felhős telepítés

| Komponens | Felhős elérés |
| --- | --- |
| Frontend | [Tanulási terheléstervező](https://study-load-planner-gnno3fxa4xebnqfrbyfngd.streamlit.app/) |
| Backend | [study-load-planner-api.onrender.com](https://study-load-planner-api.onrender.com) |
| API-dokumentáció | [Interaktív API-dokumentáció](https://study-load-planner-api.onrender.com/docs) |

A gépről végzett inicializáláshoz a Render **External Database URL**, a vele azonos régióban futó backendhez az **Internal Database URL** szükséges. A sémát `postgresql+psycopg://` értékre állítjuk, és `sslmode=require` paramétert használunk (`?`, meglévő paramétereknél `&` után). [Kapcsolódási útmutató](https://render.com/docs/postgresql-creating-connecting)

Új környezetben a `cp -n .env.render.example .env.render` megőrzi a meglévő konfigurációt. A valódi értékek kézi kitöltése után, a saját terminálodban:

```bash
.venv/bin/python -m dotenv -f .env.render run -- .venv/bin/python -m backend.init_db
```

A `-f` után projekten kívüli konfigurációs fájl is megadható. A parancs a hiányzó felhős táblákat hozza létre; helyi adatokat nem másol át.

A GitHub-tárolóhoz kapcsolt Render **Web Service** beállításai:

| Beállítás | Érték |
| --- | --- |
| Name / Branch | `study-load-planner-api` / `main` |
| Region / Instance Type | `Frankfurt` / `Free` |
| Runtime / Root Directory | `Python 3` / üres, a projekt gyökere |
| Python-verzió | `.python-version`: `3.14.7`; az esetleges `PYTHON_VERSION` is ezzel egyezzen |
| Build Command | `python -m pip install -r requirements.txt` |
| Start Command | `python -m uvicorn backend.main:app --host 0.0.0.0 --port $PORT` |
| Health Check Path | `/health` |
| Auto-Deploy | `Off`; később `Manual Deploy → Deploy latest commit` |

Az első telepítéskor a `DATABASE_URL` értékét kézzel, a Render **Environment** beállításaiban adjuk meg.

Adatbáziscsere előtt a Render **Health Check Path** értéke legyen `/health`. Így a backend a két adatbázis közötti átmenetben is elérhető maradhat. A `/health/db` ilyenkor hibát jelezhet, ami miatt a [Render leállíthatja a forgalmat](https://render.com/docs/health-checks).

A **Streamlit Community Cloud** telepítéséhez válaszd a `trezbal/study-load-planner` tároló `main` ágát, a `frontend/app.py` belépési pontot és a Python 3.14-et. Az **Advanced settings → Secrets** mezőben add meg a backend címét és az indítási késleltetéshez igazított időkorlátot.

```toml
BACKEND_URL = "https://study-load-planner-api.onrender.com"
HTTP_TIMEOUT_SECONDS = "90"
```

**Ellenőrzés.** 2026. december 11-én a `/health`, `/health/db`, `/subjects`, `/tasks` és `/openapi.json` végpont `200` választ adott. Egy fiktív tantárgy mentése és visszalistázása az API-n keresztül sikerült. December 12-én a felhős frontend is betöltődött. A teljes adatút ellenőrzéséhez a **Tantárgyak → Lista** nézetben keresd meg az API-n keresztül felvett tantárgyat.

A Render Free backend 15 perc inaktivitás után leállhat, az újraindulás körülbelül egy perc. A helyi fájlrendszere nem tartós. Az ingyenes PostgreSQL 30 nap után elérhetetlenné válik, és munkaterületenként egy aktív ingyenes példány engedett. A bemutató előtt az alkalmazást el kell indítani. [Render csomagkorlátok](https://render.com/docs/free)

További telepítési források: [FastAPI Renderen](https://render.com/docs/deploy-fastapi), [Python-verzió](https://render.com/docs/python-version), [Streamlit Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud).

## Karbantartás

Az állapotlekérdezéshez a helyi `.env.render` fájlban állítsd be a `RENDER_POSTGRES_ID` azonosítót és a `RENDER_API_KEY` kulcsot. A [Render API-kulcshoz](https://render.com/docs/api-keys) elegendő a **Postgres instances → Read** jogosultság.

| Parancs a projekt gyökeréből | Működés |
| --- | --- |
| `.venv/bin/python -m maintenance` | Egyetlen ellenőrzés, majd kilépés |
| `.venv/bin/python -m maintenance --db-info` | A példány neve, csomagja, régiója, PostgreSQL-főverziója, tárhelye (ha ismert), állapota és lejárata. Csak olvas, a kapcsolati adatokat kihagyja. |
| `.venv/bin/python -m maintenance --state` | Az utoljára mentett példánycsere azonosítója, lépése és időpontja. Helyben fut, Render-kulcs nélkül is használható. |
| `.venv/bin/python -m maintenance --check-target` | Megkeresi a mentett csere célpéldányát, és eltérésnél csak a mezőneveket írja ki. A Renderen csak olvas, a mentett lépést nem módosítja. |
| `.venv/bin/python -m maintenance --watch` | Azonnali ellenőrzés, majd ismétlés a `Ctrl+C` leállításig |
| `.venv/bin/python -m maintenance --preflight` | A csere előfeltételeinek vizsgálata felhős módosítás és csereindítás nélkül |
| `.venv/bin/python -m maintenance --backup` | Mentés a Render-adatbázisból, majd helyi próbavisszaállítás |
| `.venv/bin/python -m maintenance --test-restore FÁJL` | Meglévő mentés újabb helyi próbája felhős kapcsolat nélkül. A `FÁJL` helyére a kiírt `backup.json` útvonalát írd. |

Az ütemező az előző ellenőrzés végétől vár `CHECK_INTERVAL_SECONDS` másodpercet. Az alapérték 3600, próbához a `.env.render` fájlban megadható például `CHECK_INTERVAL_SECONDS=15`. Módosítás után indítsd újra az ellenőrzőt. A `maintenance_state/scheduler.lock` fájl zárolása projektenként egy ütemezőt enged futni.

A program aszinkron GET kéréssel lekéri az [adatbázispéldány](https://api-docs.render.com/reference/retrieve-postgres) állapotát és a lejáratot, ha elérhető. Az eredményt a konzolra naplózza, a lejáratot UTC-ben jelzi. Átmeneti hibánál ellenőrzésenként legfeljebb háromszor próbálkozik, majd az ütemező a következő időpontban folytatja. Hitelesítési vagy jogosultsági hibánál leáll.

### Karbantartási mód

Helyi próbához állítsd le a futó alkalmazást, majd indítsd a `MAINTENANCE_MODE=true mise run start` paranccsal. A [helyi felületen](http://127.0.0.1:8501) próbálj menteni egy tantárgyat. A felület jelzi a karbantartást és megőrzi a beírt nevet. A tantárgyak és feladatok POST és PATCH végpontjai `503` választ adnak `X-Maintenance-Mode: true` fejléccel. A listázás, az állapotellenőrzés és a `POST /planning/analyze` továbbra is használható.

A próbát a `Ctrl+C` után a szokásos `mise run start` paranccsal zárhatod le. A tartós beállítás helye a backend helyi `.env` fájlja vagy a Render szolgáltatás környezete. A változtatás a backend újraindításakor lép életbe. A helyi próba a felhős backend írásait nem tiltja le.

**Felhős kapcsolás** előtt egyszer telepítsd a `/health` válaszában az `X-Maintenance-Mode` fejlécet küldő verziót a Renderen (`Manual Deploy → Deploy latest commit`). Az Auto-Deploy maradjon `Off`. A helyi `.env.render` fájlban add meg a Web Service `srv-` kezdetű `RENDER_SERVICE_ID` azonosítóját és a nyilvános `RENDER_BACKEND_URL` címet a [minta](.env.render.example) szerint.

| Parancs | Hatás | A Render-kulcs [további jogosultságai](https://render.com/docs/api-keys) |
| --- | --- | --- |
| `.venv/bin/python -m maintenance --maintenance status` | Ellenőrzi a szolgáltatást és kiolvassa az aktuális írástiltást | Web and private services… → Read |
| `.venv/bin/python -m maintenance --maintenance on` | Bekapcsolja az írástiltást | A fentieken felül Environment variables and secret files → Write, Deployment information → Read, Run deployments → Run |
| `.venv/bin/python -m maintenance --maintenance off` | Újra engedélyezi az írást | Ugyanaz, mint az `on` esetén |

Változáskor a program [beállítja a MAINTENANCE_MODE értékét](https://api-docs.render.com/reference/update-env-var), [újra telepíti a meglévő buildet](https://api-docs.render.com/reference/create-deploy), majd a `/health` válaszával ellenőrzi a hatást. Megszakításkor a mentett beállítás eltérhet a futó verzióétól. Újabb kapcsolás előtt ellenőrizd a Renderen az Environment és az Events lapot. A `--watch` csak olvas.

Az író API-kérések [megosztott PostgreSQL-zárat](https://www.postgresql.org/docs/17/functions-admin.html#FUNCTIONS-ADVISORY-LOCKS) tartanak a tranzakció végéig. A mentés külön tranzakcióban legfeljebb 15 másodpercig vár a kizárólagos zárra. Ha nem kapja meg, leáll. A pillanatképet a várakozás után olvassa be.

### Mentés és helyi próba

A mentéshez a `.env.render` fájlban a forrás `RENDER_POSTGRES_ID` azonosítója és a külső, TLS-t használó `DATABASE_URL` szükséges. A program egyetlen, csak olvasó tranzakcióban exportálja a `subjects` és a `tasks` táblát. A Gitből kizárt `backups/` mappában mentésenként külön könyvtár készül. A `backup.json` tartalmazza a forrás azonosítóját, az UTC-időpontot, a rekordokat és az ellenőrző számítást. A `backup.sha256` fájlt őrizd meg mellette. A mentés titkosítatlan alkalmazásadatokat tartalmaz, kezeld bizalmasan.

A próbához fusson a Docker. A program ellenőrzi a fájlokat, majd külön `postgres:17.6-bookworm` konténerben létrehozza a sémát, visszatölti az adatokat és beállítja az azonosítók számlálóit. Összeveti az összes rekordot, a kapcsolatokat és a terhelést a mentés UTC-napjával és napi 2 órával. Az új azonosítókat próbabeszúrással ellenőrzi. A végén a próbakonténer megszűnik, a mentés megmarad. A fejlesztői adatbázis változatlan.

A `--backup` önmagában nem kapcsolja be az írástiltást. A végső mentés előtt az írástiltás bekapcsolása után még meg kell várni a [korábbi példány leállását](https://render.com/docs/deploys). A `--maintenance on` csak az új backend állapotát igazolja.

### Előellenőrzés és egyszeri engedély

1. A Docker fusson. A `.env.render` fájlban a kijelölt projekt `RENDER_POSTGRES_ID`, `RENDER_SERVICE_ID`, `RENDER_BACKEND_URL` és `RENDER_API_KEY` értékei szerepeljenek. A csere a [Render API-tól](https://api-docs.render.com/reference/retrieve-postgres-connection-info) kéri le a kapcsolati címeket, és csak memóriában tartja őket.
2. Futtasd a `.venv/bin/python -m maintenance --preflight` parancsot. Ellenőrzi a forrást, a szolgáltatást, a munkaterületet, az [aktív Free példányok számát](https://render.com/docs/free#free-postgres), az API olvasási hozzáféréseit, a két tábla olvashatóságát, a Dockert és a mentési mappa írhatóságát. Ugyanezek az ellenőrzések a csere kezdetén is lefutnak.
3. A Render **Account Settings → API Keys** részén ellenőrizd a [kulcs jogosultságait](https://render.com/docs/api-keys). A karbantartási módhoz fent felsorolt jogok mellett a **Postgres instances → Read & write** és a **Postgres credentials and connection details → Read** szükséges. A `--preflight` az írási jogokat és a későbbi létrehozás sikerét nem tudja igazolni. A `--permissions-checked` a kézi ellenőrzést nyugtázza.

**A következő parancsok véglegesen törölhetik a kijelölt forrást.** Csak erre engedélyezett, fiktív adatokat tartalmazó környezetben használd őket. A `FORRÁS` helyére az eredeti `dpg-` kezdetű azonosító kerül. Válassz egyetlen indítási módot.

| Mód | Parancs |
| --- | --- |
| Tervezett csere azonnal | `.venv/bin/python -m maintenance --swap --approve-delete FORRÁS --permissions-checked` |
| Tervezett csere később | `.venv/bin/python -m maintenance --swap-at IDŐPONT --approve-delete FORRÁS --permissions-checked` |
| Megszakadt csere folytatása | `.venv/bin/python -m maintenance --resume --approve-delete FORRÁS --permissions-checked` |

Az `IDŐPONT` jövőbeli, időzónás ISO 8601 érték, például `2026-12-16T18:00:00+01:00`. Az időzítés előtt állítsd le az esetleg futó `--watch` folyamatot. A terminált hagyd nyitva. A vezérlő azonnal, majd a beállított időközönként és az esedékességkor ellenőriz. Lejárat utánra nem fogad el időpontot. A `Ctrl+C` a várakozást megszakítja. Sikeres csere után az új példányt ellenőrzi, majd kilép. A sima állapotlekérdezések a mentett új azonosítót követik. Újabb csere vagy önálló mentés előtt frissítsd a helyi `RENDER_POSTGRES_ID` és `DATABASE_URL` értékét.

### A példánycsere lépései

A [`run_swap()`](maintenance/controller.py) egyetlen Free adatbázispéldány cseréjét vezérli. A hívónak külön meg kell adnia a törlésre engedélyezett forrás azonosítóját. A vezérlő ellenőrzi a szolgáltatást, bekapcsolja az írástiltást, majd a [Render leállási rendje](https://render.com/docs/deploys#zero-downtime-deploys) szerint 60 másodpercet és a beállított leállási időt várja ki. Ismeretlen leállási idővel összesen 360 másodpercet vár. Újra ellenőrzi az írástiltást, majd elkészíti a végső mentést.

A [`delete_source()`](maintenance/deletion.py) külön megadott forrásazonosítóhoz köti a [végleges törlést](https://api-docs.render.com/reference/delete-postgres). Ellenőrzi a mentést, próbavisszaállítást végez, majd összeveti a forrás adatait a mentéssel, és újra ellenőrzi az írástiltást. A törlési kérést egyszer küldi el. Sikeres válasz után legfeljebb öt percig ellenőrzi a példány eltűnését. Bizonytalan eredménynél leáll.

A vezérlő a forrás törlésének igazolása után létrehozza az új Free példányt, megvárja az elérhetőségét, majd visszatölti az adatokat. A [`switch_database()`](maintenance/providers/service.py) az új példány belső címére állítja a backend `DATABASE_URL` változóját. A telepítés után a `/health/db` SQL-lekérdezéssel ellenőrzi a kapcsolatot. Karbantartás alatt az `X-Database-Fingerprint` fejléc a gépnév és az adatbázisnév SHA-256 lenyomatát tartalmazza.

A [`verify_switch()`](maintenance/verification.py) összeveti a `GET /subjects` és a `GET /tasks` válaszát a mentéssel. Egyezés esetén közvetlenül az új adatbázisba ír egy próbatantárgyat és egy hozzá tartozó feladatot. Ellenőrzi a kiosztott azonosítókat és a kapcsolatot, majd visszagörgeti a tranzakciót. A próbarekordok eltűnnek, az azonosítók számlálói előreléphetnek. A vezérlő siker esetén rögzíti az új aktív példányt (`verified`), feloldja az írástiltást, majd a `/health/db` sikeres ellenőrzésével zárja a futást (`done`).

### Megszakított példánycsere

A [helyi állapot](maintenance/state.py) a Gitből kizárt `maintenance_state/swap.json` fájlba kerül. A csere végéig őrizd meg ezt a fájlt, a végső mentést és a hozzá tartozó `.sha256` fájlt. A program egyszerre egy cserét enged ugyanabban a projektmappában. Folytatáskor ellenőrzi a mentés eredeti ellenőrzőösszegét is.

A [folytatás](maintenance/recovery.py) a mentett lépéstől függ.

| Lépés | Ellenőrzés megszakítás után |
| --- | --- |
| `locking` | Az írástiltásnak már aktívnak kell lennie a forráson. A leállási időt újra kivárja. |
| `deleting` | Eltűnt-e a forráspéldány? A törlést nem ismétli meg. |
| `creating` | A [Render példánylistájában](https://api-docs.render.com/reference/list-postgres) pontosan egy példány felel-e meg a futás egyedi nevének és a kért beállításoknak? A `--check-target` ezt külön is ellenőrzi. A `--resume` itt már nem kér újabb létrehozást vagy törlést. |
| `restoring` | Üres célba visszatölti az adatokat. Már feltöltött célnál csak a mentéssel teljesen egyező tartalmat fogadja el. |
| `switching` | Az új adatbázist használja-e a backend aktív írástiltás mellett? Új telepítést nem indít. |
| `verified` | Feloldás előtt újra ellenőrzi a célpéldányt, az írástiltást és az API adatait. |
| `unlocking` | Ellenőrzi az írástiltás megszűnését és az adatbázis-kapcsolatot. Új telepítést nem indít. |

A példány megjelenített neve és a [belső adatbázisnév](https://render.com/docs/blueprint-spec#databasename) külön mező. Az első azonosításkor a vezérlő elfogadja a kért belső névhez hozzáadott, aláhúzással kezdődő kisbetűs és számjegyes utótagot. Az új példány azonosítójával együtt rögzíti a tényleges belső nevet. Ezután a kapcsolati címeknek és a backend által jelzett adatbázisnak is pontosan ehhez kell illeszkednie.

Bizonytalan eredménynél a folyamat megáll. Ellenőrizd a `--state` kimenetét és a Render eseményeit. A fenti `--resume` az eredeti forrás engedélyével folytatja a mentett futást. A folytatás előtt hagyd változatlanul a helyi `RENDER_POSTGRES_ID` értékét és a mentett állapotot. Befejezett futásnál már csak az új példány állapotát ellenőrzi.

A [felhős cserepróba naplója és eredménye](docs/csereproba.md) bemutatja, hogyan folytatódott a megszakított futás a már létrehozott példánnyal.

## Források és AI-használat

A feladat alapja a Multi paradigmás programozási nyelvek tárgy Python-beadandójának kiírása és a [projektterv](PROJEKTTERV.md). A technológiai útmutatókhoz a [FastAPI](https://fastapi.tiangolo.com/), [Streamlit](https://docs.streamlit.io/), [SQLAlchemy](https://docs.sqlalchemy.org/) és [mise](https://mise.jdx.dev/) hivatalos dokumentációját használjuk.

**OpenAI Codex** segített a tervezésben, kódolásban, tesztelésben, dokumentációban és a felhős telepítés előkészítésében. Az eredményeket kódáttekintéssel, automatizált tesztekkel, kézzel levezetett számítási példákkal és helyi felületi próbákkal ellenőriztük. A generált kód megértése és a bemutatási felkészülés a munka része. Valódi jelszót, API-kulcsot és bizalmas adatot nem adunk át AI-eszköznek.
