# Roadmap — States of the World

Acest document descrie parcursul complet de dezvoltare al proiectului **States of the World**, pornind de la cerințele de bază ale cursului ([specificație oficială](https://gdt050579.github.io/python-course-fii/projects_a/21.html#states-of-the-world)) și extinzând aplicația cu o componentă suplimentară de **Agent AI în limbaj natural cu interfață grafică și vizualizări interactive**.

---

## Viziune & Arhitectură Generală

```text
Wikipedia ──▶ Crawler & Normalizer ──▶ Relational DB (SQLite / PostgreSQL)
                                                 │
                                                 ▼
                                       REST API (FastAPI)
                                        │              │
                                        ▼              ▼
                                 Swagger / Tests   AI Agent (LLM + Tool Calling)
                                                       │
                                                       ▼
                                           GUI (Streamlit + Plotly)
                                      [Chat în limbaj natural + Grafice]
```

### Stack Tehnologic Propus

| Componentă | Tehnologii propuse |
| :--- | :--- |
| **Limbaj** | Python 3.11+ |
| **Crawling & Parsing** | `httpx` / `requests`, `BeautifulSoup4`, `lxml` (cu respectarea rate-limiting și User-Agent) |
| **Bază de date & ORM** | `SQLite` (dezvoltare/portabilitate) sau `PostgreSQL`, `SQLAlchemy 2.0` |
| **REST API** | `FastAPI`, `Uvicorn`, `Pydantic v2` |
| **Testare & Calitate** | `pytest`, `httpx` (`TestClient`), `ruff` |
| **Logging** | `logging` (Python stdlib) sau `loguru` cu rotație de fișiere |
| **Agent AI (Extra)** | LLM cu *Tool Calling* (ex. Gemini API / OpenAI / Ollama local) conectat la endpoint-urile API |
| **GUI & Grafice (Extra)** | `Streamlit` (interfață web interactivă) + `Plotly` (grafice & hărți interactive) |

### Structura Propusă a Proiectului

```text
States-of-the-World/
├── ROADMAP.md
├── README.md
├── requirements.txt
├── .env.example
├── .gitignore
├── src/
│   ├── crawler/          # Faza 1: scraping Wikipedia, parsare infobox, curățare & validare
│   ├── db/               # Faza 2: modele SQLAlchemy, constrângeri, indecși, script populare
│   ├── api/              # Fazele 3–5: aplicația FastAPI, rute, filtrare, error handling, logging
│   ├── agent/            # Faza 7 (Extra): agent AI, definiții tools, generare specificații grafice
│   └── ui/               # Faza 7 (Extra): interfața grafică (chat + tabele + grafice Plotly)
├── data/                 # Date brute / normalizate intermediare (JSON) pentru audit & reproducibilitate
├── logs/                 # Fișiere de log (ignorate în Git)
└── tests/                # Faza 6: teste unitare și de integrare (crawler, DB, API, agent)
```

---

## Faza 0: Inițializare și Configurare Proiect

- [x] Creare repository Git și sincronizare cu GitHub (`States-of-the-World`)
- [x] Configurare `.gitignore` (excludere `.venv`, `.idea`, `.env`, fișiere `.db`, loguri)
- [ ] Creare structură de directoare (`src/`, `tests/`, `data/`)
- [ ] Configurare management dependențe (`requirements.txt` / `pyproject.toml`) și `.env.example`

---

## Faza 1: Web Crawling și Extragerea Datelor

**Obiectiv:** Construirea unui crawler care colectează informații despre toate statele lumii de pe Wikipedia și normalizează câmpurile extrase.

### Pași de implementare
- [ ] Identificarea listei complete de state suverane de pe Wikipedia (ex. *List of sovereign states*) și colectarea link-urilor către paginile individuale ale țărilor.
- [ ] Implementarea unui client HTTP responsabil (header `User-Agent` descriptiv, retry cu backoff, caching local HTML opțional pentru dezvoltare rapidă fără a suprasolicita Wikipedia).
- [ ] Parsarea infobox-urilor și a secțiunilor relevante pentru extragerea tuturor atributelor cerute:
  - `name` (numele statului)
  - `capital` (capitala / capitalele)
  - `population` (populația — valoare numerică întreagă)
  - `density` (densitatea — locuitori/km², numerică)
  - `area` (suprafața totală — km², numerică)
  - `neighbors` (statele vecine cu graniță terestră)
  - `language` (limbile oficiale / naționale)
  - `timezone` (fusurile orare, ex. `UTC+2`, `UTC-5`)
  - `political_system` (forma de guvernământ / sistemul politic)
- [ ] Curățarea și normalizarea datelor:
  - Eliminarea notelor de subsol (`[1]`, `[a]`), simbolurilor invizibile și unităților duplicate (ex. conversie `sq mi` → `km²` dacă este necesar).
  - Standardizarea formatului numeric și calculul/verificarea consistenței densității (`population / area`).
  - Tratarea cazurilor speciale: state insulare fără vecini, state fără capitală oficială sau cu capitale multiple, state cu multiple fusuri orare / limbi oficiale.
- [ ] Validarea dataset-ului extras (ex. cu scheme `Pydantic`) și raportarea eventualelor câmpuri lipsă sau anomalii.
- [ ] Salvarea dataset-ului structurat într-un format consistent (`data/countries_normalized.json`).

**Output funcțional:** Dataset structurat, curățat și validat conținând toate statele și atributele cerute într-un format consistent.

---

## Faza 2: Design-ul Bazei de Date și Popularea

**Obiectiv:** Proiectarea unei scheme relaționale bine normalizate și popularea bazei de date cu datele extrase în Faza 1.

### Pași de implementare
- [ ] Proiectarea schemei relaționale (normalizare 3NF):
  - `countries` (`id`, `name`, `capital`, `population`, `density`, `area`, `political_system_id`, `wikipedia_url`, `updated_at`)
  - `political_systems` (`id`, `name`) — sau categorie normalizată (ex. republică parlamentară, monarhie constituțională etc.)
  - `languages` (`id`, `name`) + tabelă de legătură `country_languages` (`country_id`, `language_id`)
  - `timezones` (`id`, `utc_offset`) + tabelă de legătură `country_timezones` (`country_id`, `timezone_id`)
  - `country_neighbors` (`country_id`, `neighbor_id`) — relație Many-to-Many (self-referencing)
- [ ] Definirea constrângerilor de integritate:
  - `PRIMARY KEY`, `FOREIGN KEY` (cu `ON DELETE CASCADE` unde are sens)
  - `UNIQUE` (ex. nume unic de țară, perechi unice în tabelele pivot)
  - `NOT NULL` pentru câmpurile esențiale
  - `CHECK` constraints (`population >= 0`, `area > 0`, `density >= 0`, `country_id != neighbor_id`)
- [ ] Maparea câmpurilor din dataset-ul normalizat către tabelele relaționale (inclusiv rezolvarea numelor vecinilor către `country_id`).
- [ ] Implementarea scriptului idempotent de creare a tabelelor și populare a bazei de date (rulabil repetat fără dubluri).
- [ ] Verificarea integrității post-populare (număr total de țări, acoperirea relațiilor de vecinătate, limbi și fusuri orare).

**Output funcțional:** Bază de date relațională complet populată, cu constrângeri active, reflectând toate statele și atributele acestora.

---

## Faza 3: Setup REST API și Rute de Bază

**Obiectiv:** Implementarea unui REST API cu rute `GET` pentru interogările principale.

### Pași de implementare
- [ ] Configurarea aplicației `FastAPI` (structură modulară cu `APIRouter`, injectare de dependențe pentru sesiunea DB, configurare CORS).
- [ ] Definirea schemelor de răspuns (`Pydantic`) pentru serializare clară și predictibilă în format JSON.
- [ ] Implementarea rutelor de bază:
  - `GET /health` — verificare stare API și conexiune DB
  - `GET /top-10-population` — top 10 state după populație (descrescător)
  - `GET /top-10-density` — top 10 state după densitate (descrescător)
  - `GET /countries` — listarea statelor (cu paginare de bază)
  - `GET /countries/{name}` — detalii complete pentru un stat specific
- [ ] Verificarea manuală prin Swagger UI (`/docs`) și verificarea acurateței datelor returnate.

**Output funcțional:** REST API funcțional care returnează răspunsuri JSON corecte pentru top 10 populație, top 10 densitate și detaliile statelor.

---

## Faza 4: Rute Avansate de Interogare și Filtrare

**Obiectiv:** Extinderea API-ului cu rute și parametri flexibili de filtrare și căutare.

### Pași de implementare
- [ ] Implementarea filtrării flexibile prin query parameters și/sau endpoint-uri dedicate:
  - Filtrare după fus orar: `GET /countries?timezone=UTC+2` (sau `GET /countries/by-timezone/{timezone}`)
  - Filtrare după limbă: `GET /countries?language=Romanian` (sau `GET /countries/by-language/{language}`)
  - Filtrare după sistem politic: `GET /countries?political_system=Republic`
  - Filtrare după vecini: `GET /countries/{name}/neighbors` și `GET /countries?neighbor=Romania` (plus filtrare pentru țări fără vecini / insulare)
- [ ] Suport pentru filtrare combinată (ex. limbă + sistem politic + intervale `min_population` / `max_population`, `min_area` / `max_area`).
- [ ] Suport pentru sortare (`sort_by`, `order=asc|desc`), căutare case-insensitive și paginare (`limit`, `offset`).
- [ ] Endpoint-uri de agregare/statistici (ex. `GET /stats/summary`, `GET /stats/by-political-system`, `GET /stats/by-language`) utile atât utilizatorilor API, cât și agentului din Faza 7.

**Output funcțional:** API capabil să execute interogări complexe și combinate pe toate dimensiunile cerute, returnând liste corecte și structurate în JSON.

---

## Faza 5: Optimizare API și Gestionarea Erorilor

**Obiectiv:** Asigurarea performanței stabile a interogărilor și a unui comportament robust în fața erorilor.

### Pași de implementare
- [ ] Adăugarea indecșilor relevanți în baza de date:
  - Indecși pe `countries(population DESC)`, `countries(density DESC)`, `countries(area DESC)`, `countries(name)`
  - Indecși pe cheile străine din `country_languages`, `country_timezones`, `country_neighbors` și `countries(political_system_id)`
- [ ] Optimizarea interogărilor SQL:
  - Eliminarea query-urilor de tip *N+1* prin eager loading (`selectinload` / `joinedload`)
  - Verificarea planurilor de execuție (`EXPLAIN QUERY PLAN`) pentru rutele critice
- [ ] Gestionare centralizată și coerentă a erorilor:
  - Format standardizat pentru toate erorile (`status_code`, `error`, `message`, `path`, `timestamp`)
  - Tratarea corectă a rutelor inexistente (`404 Not Found`), resurselor negăsite (`404`), parametrilor invalizi (`400` / `422 Unprocessable Entity`) și erorilor interne (`500 Internal Server Error` fără expunerea stack trace-ului către client)
- [ ] Validarea strictă a parametrilor de intrare (ex. limite de paginare, câmpuri valide pentru `sort_by`, format UTC valid).

**Output funcțional:** API rapid, indexat corespunzător, cu performanță previzibilă și mesaje de eroare clare și informative.

---

## Faza 6: Testare, Logging și Documentație

**Obiectiv:** Garantarea calității codului prin teste automate, observabilitate prin logging și documentație completă de utilizare.

### Pași de implementare
- [ ] **Teste automate (`pytest`)**:
  - *Crawler*: teste unitare pe fixture-uri HTML salvate local (parsare populație, densitate, suprafață, vecini, cazuri limită) — rapide și independente de internet.
  - *Bază de date*: teste pentru constrângeri, unicitate, relații M:N și scriptul de populare pe o bază de date izolată (in-memory SQLite).
  - *API*: teste de integrare cu `TestClient` pentru toate rutele (`top-10`, filtre simple și combinate, sortare, paginare, erori `400`/`404`/`422`).
- [ ] **Logging structurat**:
  - Middleware FastAPI care înregistrează fiecare request (metodă, URL, query params, status HTTP, durată în ms) și toate excepțiile/erorile.
  - Logging dedicat și pentru etapele crawler-ului și ale populării DB.
  - Scriere atât în consolă, cât și în fișiere rotative din directorul `logs/`.
- [ ] **Documentație**:
  - Îmbogățirea documentației OpenAPI/Swagger cu descrieri, tag-uri și exemple de răspunsuri.
  - Redactarea fișierului `README.md` cu instrucțiuni pas cu pas: instalare, rulare crawler, inițializare DB, pornire API, rulare teste, exemple de cereri (`curl` / HTTP).

**Output funcțional:** Aplicație complet testată, documentată, cu logging complet al cererilor și erorilor și comportament predictibil.

---

## Faza 7 (Extra): Agent AI în Limbaj Natural cu Interfață Grafică și Grafice

**Obiectiv:** Adăugarea unei interfețe grafice interactive în care utilizatorul poate pune întrebări în limbaj natural despre statele lumii și primește răspunsuri bazate strict pe datele din aplicație, însoțite automat de **grafice interactive relevante**.

### 7.1. Arhitectura Agentului Conversațional
- [ ] Integrarea unui model LLM cu suport pentru **Tool Calling / Function Calling** (arhitectură configurabilă via `.env`, ex. Gemini API / OpenAI / Ollama local).
- [ ] Expunerea funcționalităților aplicației ca *tools* pentru agent (apelând REST API-ul construit în Fazele 3–5):
  - `get_top_countries(metric, limit)` (populație, densitate, suprafață)
  - `search_countries(language, timezone, political_system, neighbor, min_pop, max_pop, ...)`
  - `get_country_details(name)` și `get_country_neighbors(name)`
  - `get_aggregated_stats(group_by, metric)` (ex. distribuție pe sisteme politice, limbi vorbite)
  - `compare_countries(country_names, metrics)`
- [ ] Gestionarea memoriei conversației (întrebări de follow-up, ex. *"Dar care dintre ele are cea mai mare suprafață?"*).
- [ ] Garantarea acurateței: răspunsurile folosesc exclusiv datele returnate de tool-uri, cu mesaje clare dacă o informație lipsește sau întrebarea este în afara domeniului.

### 7.2. Motorul de Generare Automată a Graficelor
- [ ] Definirea unui strat de vizualizare cu **Plotly** care primește datele structurate și o specificație de grafic aleasă de agent (sau selectată automat în funcție de tipul întrebării):
  - **Bar Chart / Horizontal Bar Chart**: top-uri și comparații directe (ex. *Top 10 țări după populație*, *Densitatea vecinilor României*).
  - **Scatter / Bubble Chart**: relații între indicatori numerici (ex. *Suprafață vs. Populație*, dimensiunea bulei = densitate).
  - **Pie / Donut Chart**: ponderi și distribuții categoriale (ex. *Distribuția sistemelor politice*, *Top limbi după numărul de state*).
  - **Hartă Choropleth interactivă (World Map)**: evidențierea geografică a țărilor filtrate (ex. *Toate țările din fusul orar UTC+2* sau *Țările vorbitoare de franceză*).
  - **Graf de vecinătate (opțional)**: vizualizarea rețelei de vecini pornind de la o țară selectată.
- [ ] Suport pentru hover tooltips informative, zoom, selecție și descărcare a graficului (PNG) și a datelor (CSV).

### 7.3. Interfața Grafică (GUI)
- [ ] Construirea aplicației web cu **Streamlit** conectată la API + Agent:
  - Zonă principală de **Chat în limbaj natural** (română și engleză).
  - Afișare bogată în fiecare răspuns: text explicativ concis + **grafic interactiv Plotly** + tabel expandabil cu datele sursă.
  - **Întrebări sugerate (quick prompts)** pentru pornire rapidă (ex. *"Arată-mi top 10 țări după densitate cu grafic"*, *"Compară populația și suprafața vecinilor României"*, *"Ce țări folosesc UTC+2 și ce sistem politic au?"*).
  - **Sidebar informativ**: statistici generale despre baza de date, selector de temă/tip grafic preferat, buton de resetare conversație și indicator de stare a API-ului.
- [ ] Teste de bază pentru tool-urile agentului și funcțiile de generare a graficelor.

**Output funcțional:** Interfață grafică intuitivă cu un agent conversațional care răspunde în limbaj natural pe baza datelor reale ale proiectului și generează automat grafice și hărți interactive relevante pentru fiecare cerere.

---

## Rezumat Milestone-uri

| Fază | Descriere | Status |
| :--- | :--- | :--- |
| **Faza 0** | Inițializare proiect, Git & Roadmap | 🟡 În curs |
| **Faza 1** | Web Crawling & Normalizare Date (Wikipedia) | ⬜ Neînceput |
| **Faza 2** | Schemă Bază de Date & Populare | ⬜ Neînceput |
| **Faza 3** | REST API de Bază (`/top-10-population`, `/top-10-density`) | ⬜ Neînceput |
| **Faza 4** | Rute Avansate de Filtrare & Agregări | ⬜ Neînceput |
| **Faza 5** | Optimizare, Indexare & Error Handling | ⬜ Neînceput |
| **Faza 6** | Testare Automată, Logging & Documentație | ⬜ Neînceput |
| **Faza 7 (Extra)** | Agent AI în Limbaj Natural + GUI + Grafice Interactive | ⬜ Neînceput |
