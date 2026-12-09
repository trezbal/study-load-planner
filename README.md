# Study Load Planner

ZH- és beadandóterhelés-tervező a Multi paradigmás programozási nyelvek tárgy Python-beadandójához.

## Cél

Tantárgyak, ZH-k és beadandók nyilvántartása, javasolt munkasorrend és határidőnkénti terhelés megjelenítése. A rendszer a határidőkig szükséges munkaórákat összeveti a rendelkezésre álló tanulási kapacitással, és jelzi a kapacitáshiányt.

## Állapot

A helyi alkalmazás FastAPI-backendből, háromoldalas Streamlit-felületből és Dockerben futó PostgreSQL-ből áll. A tantárgyak listázhatók, felvehetők és átnevezhetők; a feladatok listázhatók, felvehetők, hátralévő idejük és készültségük módosítható. A terheléstervezés a saját API-n keresztül számol, táblázatban és diagramon mutatja a határidőnkénti munkaigényt, és külön kezeli a lejárt feladatokat.

A felhős PostgreSQL-adatbázist Renderen, Frankfurt régióban létrehoztuk, és a táblák inicializálása sikeres volt. A backend és a frontend felhős telepítése, a karbantartó program, a GitHub Actions és a dokumentált felhős cserepróba még hátravan. Napi beosztás, heti diagram, naptár és százalékos haladásjelzés nem része a jelenlegi minimumváltozatnak.

- [Projektterv](PROJEKTTERV.md): funkciók, számítási szabály, adatmodell és megvalósítási sorrend.
- [Feladatkiírás](Python_Beadandó.pdf): a beadandó eredeti követelményei.

Elkészült a tantárgyak `Subject` ORM-modellje (`backend/models/subject.py`): a `subjects` táblában egy automatikusan kiosztott egész `id` és egy kötelező, legfeljebb 200 karakteres `name` oszlop szerepel. A modell deklarálása önmagában nem hozza létre a táblát. Az inicializáló parancs, a `GET /subjects` listázó, a `POST /subjects` felviteli és a `PATCH /subjects/{subject_id}` módosító API-végpont elkészült, a mentést és visszaolvasást külön tesztadatbázisban ellenőrizzük. A frontend mindhárom műveletet használja.

A `Task` modell (`backend/models/task.py`) a `tasks.subject_id` idegen kulccsal a `subjects.id` mezőre hivatkozik. A `task_type` mező két megengedett értéke `zh` és `beadando`. Fix értékkészlethez nincs külön típustábla. A hátralévő munkaórákat két tizedesjeggyel tároljuk. A feladatok listázása, felvitele és módosítása API-n és felületen is elérhető. Mentéskor a kész feladat hátralévő idejét a service nullázza; a nulla óraszám önmagában nem jelenti, hogy a feladat elkészült.

A `backend/schemas/subject.py` `SubjectCreate` Pydantic-sémája ellenőrzi a bemenetet: a név kötelező szöveg, a szélső szóközök levágása után 1–200 karakter hosszú. A trimmelés a hosszellenőrzés előtt történik, a belső szóközök megmaradnak. A hibás bemenet `ValidationError` hibát okoz; az API-bemenet validációs hibájából a FastAPI `422` választ készít.

A `backend/services/subjects.py` `create_subject(session, data)` függvénye a validált `SubjectCreate` objektumot fogadja. Létrehozza az ORM-példányt, a kapott Session segítségével menti és commitolja, majd visszaolvassa az adatbázisban tárolt értékeket. A névellenőrzést nem ismétli meg; a belső hívók és tesztek is a sémán keresztül készítik elő az adatot. A típusjelölés önmagában nem végez futásidejű validálást: a hívónak ténylegesen létre kell hoznia a `SubjectCreate` objektumot. Sikertelen adatbázis-mentésnél rollback történik és a hiba továbbterjed. A Session létrehozása és lezárása a hívó feladata; az API külön munkamenetet kap minden kéréshez.

## Technológiák és környezet

Támogatott és ellenőrzött helyi környezet: macOS, Python **3.14.7**, mise és futó Docker Compose. A fejlesztői rendszerben csak az adatbázis fut konténerben; a backend és frontend a közös `.venv` környezetből indul. A teljes alkalmazás konténerizálása még nem készült el.

A helyi Python-verziót a `mise.toml`, a Renderen használandó azonos verziót a `.python-version` rögzíti. Python-verzió váltásakor mindkét fájlt frissíteni kell. A telepített közvetlen és közvetett függőségek verzióit a `requirements.txt` rögzíti. A `requirements.in` a közvetlen függőségek listája, a későbbi tudatos verziófrissítéshez; normál telepítéshez a rögzített `requirements.txt` használandó. Az adatbázis képe `postgres:17.6-bookworm`.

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

Az első indítás előtt indítsd el a Docker motort, majd hozd létre az alkalmazás tábláit:

```bash
mise run db:up
mise run db:init
```

A `db:up` az adatbázis-konténert indítja és megvárja a készenlétét; a Docker motor elindítása önmagában ezt nem helyettesíti. A `db:init` a `.env` `DATABASE_URL` értéke szerinti adatbázisban hozza létre a hiányzó `subjects` és `tasks` táblákat. Újrafuttatható, meglévő adatot nem töröl és nem tölt fel kezdőadatot. Meglévő táblák szerkezetét nem módosítja; ez még nem migrációs rendszer. Mise nélkül ugyanaz: `.venv/bin/python -m backend.init_db`. A tábla létrehozásához nem kell elindítani a backendet vagy a frontendet.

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

A `.env.example` a helyi környezet, a `.env.render.example` a felhős adatbázis-kapcsolat titokmentes mintája. A valódi értékeket a felhasználó kézzel állítja be a Gitből kizárt `.env`, illetve `.env.render` fájlban. A backend a `DATABASE_URL`, a frontend a `BACKEND_URL` és `HTTP_TIMEOUT_SECONDS` értékét olvassa. A PostgreSQL-beállítások és a helyi port a Compose számára a `.env` fájlban vannak. Környezeti változók felülírhatják a helyi konfigurációt. A backend címe és a kapcsolati titkok nem kerülnek a felületre vagy a naplóba.

## Backend telepítése Renderre

A telepítési beállításokat előkészítettük; a backend felhős működését még nem ellenőriztük. A helyi `start.py` a fejlesztői komponenseket indítja. Renderen a FastAPI-backend külön Web Service-ként fog futni, a már létrehozott felhős PostgreSQL-adatbázissal.

### A felhős adatbázis inicializálása

Az első adatbázispéldány kézzel is létrehozható a Render felületén. PostgreSQL 17-et és Frankfurt régiót használunk. A táblák létrehozásához a helyi gépről a Render **External Database URL** kapcsolata szükséges; a Renderen futó backendhez ugyanebben a régióban az **Internal Database URL** használható. [Render kapcsolódási útmutató](https://render.com/docs/postgresql-creating-connecting)

A felhős kapcsolatot a felhasználó saját gépén, a `.env.render` fájlban állítja be. Új környezetben a titokmentes mintából indulhatunk; a `-n` kapcsoló megőrzi a már meglévő fájlt:

```bash
cp -n .env.render.example .env.render
```

A helyőrzőket a felhasználó kézzel cseréli a valódi kapcsolati adatokra. A `DATABASE_URL` sémája `postgresql+psycopg://` legyen a telepített driver miatt, a TLS-t pedig az `sslmode=require` kapcsolati paraméter írja elő. A valódi `.env.render` nem kerül Gitbe, és a tartalmát nem adjuk át AI-eszköznek. A `.env.render.example` kizárólag ártalmatlan mintaértékeket tartalmaz, ezért verziókövethető.

A projekt gyökeréből, a felhasználó saját termináljában futtatva:

```bash
.venv/bin/python -m dotenv \
  -f .env.render \
  run -- .venv/bin/python -m backend.init_db
```

Ha a titkos konfigurációt a projektmappán kívül tárolod, a `-f` után annak az elérési útját add meg. A fájl elhelyezése és a Gitből kizárás önmagában nem korlátozza az AI fájlolvasási jogosultságát.

Ez a felhős beállításokkal futtatja a meglévő inicializálót: létrehozza a hiányzó `subjects` és `tasks` táblákat, és megőrzi a meglévő adatokat. Kezdőadatot nem tölt be, a helyi adatbázist nem másolja át. Sikeres kimenet: `Az inicializálás kész: a subjects és a tasks tábla létezik.`

### Web Service beállításai

A kódnak a GitHub-tárolóban is elérhetőnek kell lennie. A Render **New → Web Service** felületén a projekt saját tárolóját kapcsoljuk hozzá. Az alábbi értékek a [Render FastAPI-útmutatóját](https://render.com/docs/deploy-fastapi) követik a projekt mappaszerkezetéhez igazítva.

| Beállítás | Érték |
| --- | --- |
| Name | `study-load-planner-api` |
| Region | `Frankfurt` |
| Branch | `main` |
| Language / Runtime | `Python 3` |
| Root Directory | Üresen hagyva, a tároló gyökere |
| Instance Type | `Free` |
| Build Command | `python -m pip install -r requirements.txt` |
| Start Command | `python -m uvicorn backend.main:app --host 0.0.0.0 --port $PORT` |
| Health Check Path | `/health/db` |
| Auto-Deploy | `Off` a szolgáltatás Settings oldalán |

A Render a gyökérben lévő `.python-version` alapján Python **3.14.7**-et használ. Ha a szolgáltatásnál `PYTHON_VERSION` környezeti változó is szerepel, az elsőbbséget élvez, ezért annak is ezzel kell egyeznie. [Python-verzió beállítása](https://render.com/docs/python-version)

A **Build Command** telepíti a rögzített függőségeket. A **Start Command** a `backend/main.py` fájl `app` objektumát szolgálja ki az Uvicornnal. A `0.0.0.0` a Render számára elérhető hálózati figyelést biztosítja, a `$PORT` helyére pedig a Render által megadott port kerül. A `--reload` helyi fejlesztéshez marad. [Render portbeállítások](https://render.com/docs/web-services#port-binding)

A `/health/db` a backend elérhetősége mellett valódi adatbázis-lekérdezéssel ellenőrzi a kapcsolatot. A Render ezt használja a telepítés készenlétének vizsgálatához. [Állapotellenőrzés](https://render.com/docs/health-checks)

Az `Off` kikapcsolja a későbbi automatikus telepítéseket. Új változatot a **Manual Deploy → Deploy latest commit** művelettel indítunk. A dokumentálandó hibás CI-próbát külön, a telepítéshez nem kapcsolt ágon végezzük majd. [Telepítések vezérlése](https://render.com/docs/deploys#configuring-auto-deploys)

### Adatbázis-kapcsolat beállítása és ellenőrzés

A szolgáltatás **Environment** beállításaihoz a felhasználó kézzel adja hozzá a `DATABASE_URL` változót. A Render-adatbázis **Internal Database URL** címéből induljon ki, és a sémát módosítsa `postgresql+psycopg://` értékre. A TLS-hez kerüljön a végére `?sslmode=require`; meglévő lekérdezési paramétereknél `&sslmode=require` szükséges. A valódi érték kizárólag a szolgáltató konfigurációjába kerül. [Render környezeti változók](https://render.com/docs/configure-environment-variables)

Telepítés után a Render által kiosztott HTTPS-címen ellenőrizzük:

1. `/health`: a backend válaszol.
2. `/health/db`: az adatbázis-kapcsolat működik.
3. `/docs`: elérhető az interaktív API-dokumentáció.
4. `GET /subjects`, majd egy fiktív tantárgy felvitele `POST /subjects` hívással és visszalistázása: a felhős mentés és olvasás együtt is működik.

Az üres tantárgylista helyes eredmény új adatbázisnál. A fenti ellenőrzések még elvégzendők; a telepítés sikerét és a tényleges felhős elérést ezek után dokumentáljuk.

## Jelenlegi végpontok és tesztek

- `POST /planning/analyze`: terheléselemzés a tárolt feladatokból. Bemenet például `{"reference_date": "2026-11-22", "daily_capacity_hours": "2"}`. Mindkét mező kötelező, a napi kapacitás pozitív, véges szám legyen. A `PlanningRequest` ellenőrzi a bemenetet, a végpont a `PlanningService`-t hívja. Siker esetén `200` és `PlanningResponse` érkezik a rendezett feladatokkal (`ordered_tasks`), a lejárt feladatokkal (`overdue_tasks`) és a határidőnkénti összesítéssel (`deadlines`). Üres adatbázisnál mindhárom lista üres. Hibás bemenetnél `422`, adatbázishibánál titokmentes `503` érkezik. Az elemzés nem módosít adatot, és még nem tartalmaz napi beosztást vagy heti összesítést.

A tervezési végpont a <http://127.0.0.1:8000/docs> oldalon, a Terheléstervezés csoportban próbálható ki. Az óraszámok a Decimal típus miatt JSON-szövegként szerepelnek a válaszban. A `tests/integration/test_planning_api.py` egy célzott tesztben ellenőrzi az üres eredményt, a valódi API → service → tesztadatbázis → JSON adatútvonalat, a kézzel levezetett kapacitáshiányt, a kész feladat kihagyását, az adatbázisállapot megőrzését és a nulla kapacitás elutasítását.

- `GET /tasks`: feladatok listája azonosító szerint, a tantárgy azonosítójával és nevével.
- `PATCH /tasks/{task_id}`: a megadott mezők módosítása, például `{"is_completed": true}` vagy `{"remaining_hours": "1.50"}`. Legalább az egyik mező szükséges; a kihagyott mező változatlan marad, kivéve, hogy a kész feladat hátralévő ideje mindig nulla lesz. Siker esetén `200` és a frissített feladat, hiányzó feladatnál `404`, hibás bemenetnél `422`, adatbázishibánál `503` érkezik.
- `POST /tasks`: feladat felvitele a `TaskCreate` séma alapján. Példakérés: `{"subject_id": 1, "title": "Első ZH", "task_type": "zh", "deadline": "2026-11-30", "remaining_hours": "2.50"}`. Az azonosító egy létező tantárgyra hivatkozzon. Siker esetén `201` és a mentett feladat érkezik; hiányzó tantárgynál `404`, hibás bemenetnél `422`, adatbázishibánál `503`.

A backend indításkor a `backend/logging_config.py` `configure_logging()` függvényével állítja be a közös konzolos naplózást. Alapesetben az `INFO` és magasabb szintű saját üzenetek a terminál szabványos hibakimenetén (`stderr`) jelennek meg, időponttal, szinttel és modulnévvel, például: `2026-11-08 12:30:00 | INFO | backend.api.subjects | Tantárgy létrehozva, azonosító: 1`. Az időpont a futtatókörnyezet helyi ideje. Fájlba nem mentünk naplót. Az Uvicorn saját kérés- és szervernaplói a saját formátumukban maradnak; a közös root beállítás más könyvtárak üzeneteire is hatással lehet. A `basicConfig` ismételt meghívása nem ad további handlert, és már meglévő külső root konfigurációt (például pytest alatt) nem ír felül. A backend indulása és leállása is kap INFO-bejegyzést.

- `GET /subjects`: tantárgyak listája név szerint, `id` és `name` mezőkkel. Üres táblánál `200` és `[]`; adatbázishibánál érthető, titokmentes `503` válasz. A `backend/api/subjects.py` router a service listázófüggvényét hívja. A `SubjectRead` Pydantic-válaszmodell `from_attributes=True` beállítással az ORM-példányok attribútumaiból olvassa ki az adatokat.
- `POST /subjects`: JSON-bemenet például `{"name": "  Programozás  "}`. A `SubjectCreate` ellenőrzi és normalizálja a nevet, a service elmenti a tantárgyat. Siker esetén `201 Created` és `SubjectRead` válasz érkezik az új `id` és a normalizált `name` mezővel. Hibás vagy hiányzó névnél `422` és FastAPI-validációs hibaválasz, adatbázishibánál titokmentes `503` érkezik. Azonos nevű tantárgyak felvételét jelenleg nem tiltjuk.
- `PATCH /subjects/{subject_id}`: tantárgy átnevezése, például `{"name": "Programozás II."}` bemenettel. Az azonosító pozitív egész; a `SubjectUpdate` a `SubjectCreate` névszabályait örökli. Jelenleg csak a név módosítható, ezért a PATCH törzsében is kötelező megadni. Siker esetén `200` és `SubjectRead` válasz; nem létező tantárgynál `404`, hibás bemenetnél `422`, adatbázishibánál `503` érkezik. A service `session.get()` segítségével keres, hiányzó rekordnál `None` értéket ad, amelyből az API készít `404` választ. Meglévő objektum módosításakor az ORM követi a névváltozást, ezért nem szükséges újabb `session.add()`.

A kipróbáláshoz futó PostgreSQL és inicializált `subjects` tábla szükséges. Indítsd a backendet `mise run backend` paranccsal, majd nyisd meg a <http://127.0.0.1:8000/docs> oldalt: `GET /subjects` → Try it out → Execute. Közvetlenül is megnyitható a <http://127.0.0.1:8000/subjects> cím.

A frontendhez egy másik terminálban futtasd a `mise run frontend` parancsot, majd nyisd meg a <http://127.0.0.1:8501> oldalt. A három menüpont:

- **Tantárgyak:** lista, felviteli és átnevezési űrlap. Sikeres mentés után a névmező kiürül; hibánál megmarad a beírt név. Az átnevezés a legördülő feliratát is frissíti.
- **Feladatok:** lista, felviteli és módosító űrlap. A fontosság 1–5, a hátralévő idő nemnegatív. Felvitelhez létező tantárgy szükséges. Sikeres felvitel után az űrlap alaphelyzetbe áll, készre jelölés és mentés után a hátralévő idő nulla.
- **Terheléstervezés:** kezdő dátum és pozitív napi tanulási keret megadása után az API elvégzi az elemzést. A terhelési táblázat külön mutatja az adott határidő feladataihoz szükséges időt és a kezdőnaptól addig összesen szükséges időt. A diagram ugyanezt az összesített igényt hasonlítja össze a rendelkezésre álló idővel, az oszlopok súgója a feladatneveket is mutatja. A lejártak külön listában maradnak; az összesítésből, a javasolt sorrendből és a diagramból kimaradnak.

A Lista frissítése gomb újra meghívja az API-t; nincs adatgyorsítótárazás. Üres listánál külön tájékoztatás, hálózati vagy HTTP-hibánál érthető hibaüzenet jelenik meg. A `frontend/api_client.py` kérései időkorlátosak. A frontend nem importál backend-modelleket, és nem kapcsolódik közvetlenül az adatbázishoz. A `.streamlit/config.toml` `runOnSave = true` beállítása mentés után automatikusan újrafuttatja az alkalmazást.

A `tests/integration/test_subject_frontend.py`, `test_task_frontend.py` és `test_planning_frontend.py` AppTest segítségével, helyettesített HTTP-válaszokkal futtatja a felületet. Ellenőrzik a táblázatokat, a frissítést, a beküldött adatokat, az üres eredményeket, a sikeres mentés utáni állapotot és a hibás kérések kezelését. A tervező tesztje a diagram adatainak tartalmát és a feladatneveket mutató súgót is ellenőrzi. Élő szerver és felhős erőforrás nem szükséges hozzájuk; a backend valódi API–adatbázis útvonalát külön API-tesztek vizsgálják.

Felvitelhez ugyanott: `POST /subjects` → Try it out → a kérésbe `{"name": "Programozás"}` → Execute. A válaszban kapott rekord ezután a `GET /subjects` listában és az adatbázisban is megjelenik. Ez valódi mentés; a betöltés nem Docker-induláskor történik, és még nincs fájlos import.

Átnevezéshez: `PATCH /subjects/{subject_id}` → Try it out → a létrehozáskor kapott azonosító és az új nevet tartalmazó JSON → Execute. Az azonosító változatlan marad, az új név a listázásban is megjelenik. A módosítás nem hoz létre új rekordot.

A `tests/integration/test_subject_api.py` a felvitel → adatbázis → visszalistázás útvonalat is ellenőrzi, valamint a normalizált és 200 karakteres név mentését. Az érvénytelen nevek `422` választ adnak, és nem hoznak létre rekordot. Hiányzó táblánál a felvitel is biztonságos `503` választ ad. Az ellenőrzések a valódi API-, séma-, service- és SQLAlchemy-kódot használják elkülönített tesztadatbázissal.

A PATCH-tesztek ellenőrzik a normalizált név mentését, a kiválasztott rekord változatlan azonosítóját és a többi tantárgy megőrzését. Lefedik a hiányzó rekordot, hibás útvonal-azonosítót, hibás nevet és az adatbázishibát is. A sématesztek mindkét bemeneti séma közös névszabályait vizsgálják.

Infrastruktúra-végpontok:

- `GET /health`: backend elérhetősége.
- `GET /health/db`: SQLAlchemy-n keresztül végzett `SELECT 1` lekérdezés. Kapcsolati hibánál érthető, titokmentes 503 válasz.

Ezek infrastruktúra-végpontok, nem számítanak bele a beadandó három érdemi alkalmazási végpontjába. Az adatbázis-konténer első indítása létrehozza az adatbázist; az alkalmazás tábláit külön, a `mise run db:init` paranccsal hozzuk létre. Az inicializálás ismételhetőségét és az adatok megőrzését a `tests/integration/test_init_db.py` elkülönített tesztadatbázison ellenőrzi.

```bash
mise run test
# Vagy aktivált környezetből:
python -m pytest
```

A `tests/unit/test_planning.py` a terhelésszámítás normál eseteit, határeseteit és hibás bemeneteit ellenőrzi rögzített dátumokkal és kézzel levezetett elvárt eredményekkel, több paraméterezett tesztfüggvénnyel. Ellenőrzi a sorrendet, a bemenet változatlanságát, az ismételhetőséget, a lejárt és kész feladatokat, az üres listát, a tört órákat és az egyedi azonosítókat is.

A két infrastruktúra-integrációs teszt az adatbázis-állapotellenőrzést ellenőrzi elkülönített SQLite-adatbázissal, valamint a kapcsolati hibára adott biztonságos választ. A `tests/integration/test_subject_model.py` két tantárgy mentését, egyedi automatikus azonosítóikat és új munkamenetből történő visszaolvasásukat ellenőrzi ideiglenes SQLite-adatbázisban. A `tests/integration/test_subject_api.py` a valódi API → service → tesztadatbázis → JSON-válasz útvonalat ellenőrzi előre betöltött adatokkal: státuszkódot, válaszmezőket, név szerinti sorrendet és a kapcsolódó adatbázisállapot változatlanságát is vizsgálja. Külön eset kezeli az üres listát és a hiányzó tábla miatti adatbázishibát. A tesztcsomag nem használja a fejlesztői PostgreSQL-t. A karbantartási egységtesztek még hiányoznak, ezért a teljes előírt tesztkövetelmény még nem teljesült. A függőségekből jelenleg egy Starlette TestClient deprecációs figyelmeztetés érkezik a httpx használatáról; a tesztek ettől sikeresek.

A `tests/unit/test_subject_schema.py` adatbázis nélkül ellenőrzi a séma trimmelését, az 1 és 200 karakteres határokat, valamint a hiányzó, üres, túl hosszú és hibás típusú nevek elutasítását. A tantárgymentés tesztjei (`tests/integration/test_subject_service.py`) validált sémaobjektummal ellenőrzik a mentés utáni azonosítót, a normalizált név mentését, a külön munkamenetből történő visszaolvasást és a 200 karakteres nevet. Valódi kulcsütközéses adatbázishiba után azt is ellenőrzik, hogy a visszagörgetés megtörténik, a hibás rekordok nem maradnak meg, és a munkamenetből újra lehet menteni. Ezek is elkülönített SQLite-adatbázist használnak.

## Terhelésszámítás és funkcionális szemlélet

A `backend/services/planning.py` függvényei nem olvasnak adatbázist, fájlt, hálózatot vagy rendszerórát, és nem módosítják a bemenetet. Az input és output adatosztályok változtathatatlanok.

A `backend/services/planning_service.py` `PlanningService` osztálya az objektumorientált összekötő réteg: a kívülről kapott Session segítségével betölti a tárolt feladatokat, a számításhoz szükséges öt mezőből `PlanningTask` példányokat készít, és meghívja az `analyze_workload()` függvényt. Az `analyze(daily_capacity_hours, reference_date)` a teljes `WorkloadAnalysis` eredményt adja vissza. Nem commitol, nem módosít feladatot, nem zárja le a hívó munkamenetét, és nem olvassa az aktuális dátumot. A kész feladatok kihagyása továbbra is a számítófüggvény feladata. Az adatbázis-hibákat továbbadja a hívónak. A service-t a `POST /planning/analyze` végpont használja; a külön Pydantic-válaszsémák `from_attributes=True` beállítással olvassák ki a visszaadott adatobjektumok mezőit.

A `tests/integration/test_planning_service.py` egy elkülönített adatbázison ellenőrzi az üres eredményt, az ORM-adatok átadását, a lejárt feladat elkülönítését, a fontosság szerinti sorrendet, a kész feladat kihagyását és a kézzel levezetett kapacitáshiányt. A teszt azt is ellenőrzi, hogy a tárolt feladatok adatai változatlanok maradnak.

- `order_tasks`: kihagyja a kész feladatokat; határidő, csökkenő fontosság és növekvő azonosító szerint rendez. Az azonosítóknak a teljes bemeneten egyedinek kell lenniük.
- `calculate_available_hours`: a referencia napját és a határidő napját is beszámítja, azonos hétköznapi és hétvégi kapacitással. Lejárt határidőre nulla órát ad.
- `analyze_workload`: a referencia-naptól esedékes feladatokat tervezi, a lejártakat külön listába teszi, a kész feladatokat kihagyja. Határidőnként visszaadja az aznap esedékes feladatok idejét (`task_hours`), a referencia-naptól addig összesen szükséges időt (`required_hours`), az elérhető kapacitást és a nemnegatív hiányt. Az azonos határidőjű feladatok közös összesítést kapnak; a lejárt munka nem része a jövőbeli terhelésnek.

Példa a modul közvetlen használatára:

```python
from datetime import date
from decimal import Decimal
from backend.services.planning import PlanningTask, analyze_workload

tasks = [
    PlanningTask(1, date(2026, 10, 21), Decimal("6")),
    PlanningTask(2, date(2026, 10, 21), Decimal("7")),
]
result = analyze_workload(tasks, daily_capacity_hours=2, reference_date=date(2026, 10, 17))
# Öt nap × 2 óra = 10 óra kapacitás; 13 óra munka → 3 óra hiány.
print(result.deadlines[0].shortage_hours)  # Decimal('3')
```

A napi kapacitás pozitív, a hátralévő munka nemnegatív és mindkettő véges szám. Az óraszámok számításához `Decimal` típust használunk, hogy például a 0,1 + 0,2 óra ne eredményezzen téves hiányt. A bemeneti dátumok időpont nélküli helyi naptári napok; ezek előállítása a hívó felelőssége. A prioritás csak azonos határidőnél dönt, és nem változtatja meg a teljes munkaidőt. A szabály kapacitásbecslést ad, nem garantálja a feladatok tényleges befejezését.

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
    app.py            # Streamlit belépési pont és navigáció
    api_client.py     # Backend HTTP-kliens
    views/
        subjects.py   # Tantárgyak listázása, felvitele és átnevezése
        tasks.py      # Feladatok listázása, felvitele és módosítása
        planning.py   # Tervezési űrlap, eredménytáblázatok és diagram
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

A frontend menüjét az `app.py` állítja össze `st.Page` és `st.navigation` segítségével. Az oldalsáv három `st.page_link` eleme nyitja meg a Tantárgyak, Feladatok és Terheléstervezés oldalakat; a beépített navigációt rejtve hagyjuk. A kiválasztott oldal függvénye átadja a közös API-klienst a megfelelő nézet `render()` függvényének. Az oldalankénti megjelenítés a `views/` mappában szerepel.

## AI-használat

A téma kidolgozásához, a projekttervhez, a megfelelési listához, a fejlesztői környezethez, az adatkezeléshez, az API-végpontokhoz, a terhelésszámításhoz, a Streamlit-felülethez és a tesztekhez OpenAI Codex segítségét használtuk. A követelménylistát az eredeti PDF szövegével összevetve készítettük. A megoldást kódáttekintéssel, elkülönített adatbázisú API-tesztekkel, helyettesített HTTP-válaszokat használó felületi tesztekkel és helyi böngészős próbákkal ellenőriztük. A számítások tesztjeinek elvárt eredménye kézzel levezetett, rögzített bemeneteken alapul. A működő kód megértése és a bemutatási felkészülés továbbra is a munka része.
