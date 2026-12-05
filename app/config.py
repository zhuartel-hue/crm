"""Ustawienia z zmiennych srodowiskowych (plik .env na serwerze)."""
import os

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./data/crm.db")
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-zmien-mnie")
ADMIN_LOGIN = os.environ.get("ADMIN_LOGIN", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin")
# Adres programu z internetu, np. https://faktury.1-2-3-4.sslip.io (potrzebny dla OAuth za Caddy).
PUBLIC_URL = os.environ.get("PUBLIC_URL", "")
# Dokad OAuth moze odeslac po zgodzie (konektory Claude). localhost zawsze dozwolony.
OAUTH_REDIRECT_HOSTS = [
    h.strip().lower() for h in os.environ.get("OAUTH_REDIRECT_HOSTS", "claude.ai,claude.com").split(",") if h.strip()
]
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "false").lower() == "true"

if DATABASE_URL.startswith("postgres") and (SECRET_KEY == "dev-secret-zmien-mnie" or ADMIN_PASSWORD == "admin"):
    raise RuntimeError("Na serwerze ustaw SECRET_KEY i ADMIN_PASSWORD (plik .env tworzy deploy/install.sh).")
# Co ile minut pobierac poczte w tle (0 = wylaczone, np. w testach).
# Pobieranie poczty co MAIL_SYNC_SECONDS (domyslnie co minute); stara zmienna MAIL_SYNC_MINUTES dalej dziala (0 wylacza).
MAIL_SYNC_MINUTES = os.environ.get("MAIL_SYNC_MINUTES")
MAIL_SYNC_SECONDS = int(os.environ.get("MAIL_SYNC_SECONDS") or (int(MAIL_SYNC_MINUTES) * 60 if MAIL_SYNC_MINUTES else 60))
# Pobieranie faktur kosztowych z KSeF w tle co tyle godzin (0 = tylko recznie przyciskiem).
KSEF_PURCHASE_SYNC_HOURS = float(os.environ.get("KSEF_PURCHASE_SYNC_HOURS", "6"))
# Sprawdzanie faktur cyklicznych do wystawienia co tyle minut (0 = wylaczone, tylko przycisk).
RECURRING_CHECK_MINUTES = int(os.environ.get("RECURRING_CHECK_MINUTES", "60"))
# Pobieranie operacji z podlaczonych bankow (Enable Banking) co tyle godzin (0 = tylko przyciskiem).
# Banki zwykle pozwalaja na ok. 4 pobrania w tle dziennie.
BANK_SYNC_HOURS = float(os.environ.get("BANK_SYNC_HOURS", "6"))
# Zamowienia ze sklepu i Allegro oraz statusy przesylek co tyle minut (0 = tylko przyciskiem).
INTEGRATIONS_SYNC_MINUTES = int(os.environ.get("INTEGRATIONS_SYNC_MINUTES", "10"))
# Powiadomienia push: co ile sekund zadanie w tle wysyla kolejke (0 = wylaczone).
# Skrzynka, z ktorej wychodza maile systemowe (link do zmiany hasla). To zwykla skrzynka podlaczona
# w Poczcie dowolnej firmy z tym adresem; bez niej linki nie wychodza (zostaje komenda awaryjna).
SYSTEM_MAIL_FROM = os.environ.get("SYSTEM_MAIL_FROM", "info@sygnavo.com").strip().lower()
# Co ile sekund sprawdzac zaplanowane maile (folder Zaplanowane); mail wychodzi najpozniej tyle po terminie.
MAIL_SCHEDULED_SECONDS = int(os.environ.get("MAIL_SCHEDULED_SECONDS", "30"))
ACCOUNT_MAIL_SECONDS = int(os.environ.get("ACCOUNT_MAIL_SECONDS", "20"))
PUSH_SEND_SECONDS = int(os.environ.get("PUSH_SEND_SECONDS", "60"))
# Sprzatanie magazynu plikow (obiekty bez wiersza w bazie), co ile godzin; 0 wylacza.
FILES_SWEEP_HOURS = float(os.environ.get("PLIKI_SPRZATANIE_GODZINY", "24"))
# Pomiar miejsca na dane i ostrzezenia 80% / 100% (app/quota.py), co ile minut; 0 wylacza.
QUOTA_CHECK_MINUTES = int(os.environ.get("LIMITY_MIEJSCA_MINUTY", "60"))
SYNC_WATCH_MINUTES = int(os.environ.get("STRAZ_POBIERANIA_MINUTY", "60"))  # 0 = wylaczony
# Straz przepisow (app/prawo_watch.py): co ile godzin sprawdzac w API Sejmu ustawy o swietach i krwiodawstwie.
PRAWO_WATCH_HOURS = float(os.environ.get("STRAZ_PRZEPISOW_GODZINY", "168"))  # 0 = wylaczona

# Panel testowy (test.sygnavo.com): kopia danych, ale ZERO kontaktu ze swiatem - bez wysylki maili, bez
# pobierania poczty, bez KSeF, bez banku i bez zadan w tle. Ustawiane tylko w .env instancji testowej.
TEST_PANEL = os.environ.get("TRYB_TESTOWY", "").strip().lower() in ("1", "true", "tak")
# SMS z konta Sygnavo (ARI): dostawca i klucz App-Key (plik na serwerze, nigdy w repo). Bez klucza tryb
# "z konta Sygnavo" czeka; wlasne konta klientow dzialaja niezaleznie.
SMS_PROVIDER = os.environ.get("SMS_DOSTAWCA", "justsend").strip().lower()
JUSTSEND_APP_KEY = os.environ.get("JUSTSEND_APP_KEY", "").strip()
JUSTSEND_VARIANT = os.environ.get("JUSTSEND_WARIANT", "FULL").strip().upper()  # wlasna nazwa nadawcy (DYNAMIC)
SMS_STATUS_MINUTES = int(os.environ.get("SMS_STATUS_MINUTY", "5"))
# Przeniesienie danych z innego programu (app/migracje.py): co ile sekund zadanie sprawdza zlecenia (0 = wylaczone).
DATA_MIGRATION_SECONDS = int(os.environ.get("PRZENIESIENIE_SEKUNDY", "15"))
TEST_PANEL_MSG = "Panel testowy: ta operacja jest wyłączona (bez maili, KSeF i banku)."
# Wersja kodu (skrot commita), ustawiana przez skrypt wdrozenia; widoczna w /health.
APP_VERSION = os.environ.get("APP_VERSION", "")

# Allegro: jedna wspolna aplikacja Sygnavo (publiczna, konto firmowe ARI). Klient tylko klika „Połącz z Allegro”;
# Allegro nie pozwala prosic klientow o ich wlasne Client ID i Secret. Puste = tylko stare integracje z wlasnym kluczem.
ALLEGRO_CLIENT_ID = os.environ.get("ALLEGRO_CLIENT_ID", "").strip()
ALLEGRO_CLIENT_SECRET = os.environ.get("ALLEGRO_CLIENT_SECRET", "").strip()
# Naglowek User-Agent wymagany przez regulamin Allegro REST API (art. 3.4(c)): Nazwa/Wersja (+adres dokumentacji).
# Tresci nie zmieniamy (Allegro uzywa jej do bialej listy); wolno podbic tylko wersje.
ALLEGRO_USER_AGENT = os.environ.get("ALLEGRO_USER_AGENT", "Sygnavo/1.0 (+https://sygnavo.com/allegro-api)").strip()

# Zadania w tle: "app" - watki w procesie aplikacji (jeden proces), "off" - osobny proces app.worker.
BACKGROUND_JOBS = os.environ.get("BACKGROUND_JOBS", "app").strip().lower()

# Wlasciciel Sygnavo (operator platformy): loginy/e-maile z dostepem do Panelu Sygnavo (/operator), gdzie
# wlacza sie plany i moduly klientom. Gdy puste - tylko konto z dawnego loginu ADMIN_LOGIN.
OPERATORS = [x.strip().lower() for x in os.environ.get("SYGNAVO_OPERATORZY", "").split(",") if x.strip()]

# Samodzielna rejestracja nowych firm (/rejestracja, app/signup.py). Na produkcji wlaczamy dopiero, gdy
# regulamin i dokumenty prawne sa gotowe (REJESTRACJA=tak); w panelu testowym dziala zawsze (bez maili).
SIGNUP_OPEN = os.environ.get("REJESTRACJA", "").strip().lower() in ("1", "true", "tak")
TRIAL_DAYS = int(os.environ.get("OKRES_PROBNY_DNI", "14"))
# Firma (NIP), w ktorej powstaje umowa z kazdym nowym klientem Sygnavo (zakladka Umowy). Puste = bez umowy.
SYGNAVO_SELLER_NIP = "".join(ch for ch in os.environ.get("SYGNAVO_SPRZEDAWCA_NIP", "") if ch.isdigit())
# Cloudflare Turnstile (CAPTCHA). Bez kluczy: wlasne zabezpieczenie (pytanie, pole-pulapka, czas wypelniania).
TURNSTILE_SITE_KEY = os.environ.get("TURNSTILE_SITE_KEY", "").strip()
TURNSTILE_SECRET = os.environ.get("TURNSTILE_SECRET", "").strip()
# Wersja Regulaminu i Umowy powierzenia akceptowana przy rejestracji (zapisywana przy organizacji).
TERMS_VERSION = os.environ.get("WERSJA_REGULAMINU", "2026-11-30-v2").strip()
TERMS_URL = os.environ.get("REGULAMIN_URL", "https://sygnavo.com/regulamin")
DPA_URL = os.environ.get("UMOWA_POWIERZENIA_URL", "https://sygnavo.com/umowa-powierzenia")
PRIVACY_URL = os.environ.get("POLITYKA_PRYWATNOSCI_URL", "https://sygnavo.com/polityka-prywatnosci")
# Dokad ida powiadomienia dla wlasciciela Sygnavo o klientach (nowa firma, zmiana planu, koniec okresu probnego).
# Kilka adresow po przecinku. Domyslnie adres marki Sygnavo (SYSTEM_MAIL_FROM). Operator zmienia liste w Panelu
# Sygnavo -> Powiadomienia (zapis w bazie ma pierwszenstwo). "nie" = bez maili (zostaje lista w Panelu Sygnavo).
OWNER_NOTIFY_EMAILS = [a.strip().lower() for a in (os.environ.get("SYGNAVO_POWIADOMIENIA", "").strip()
                                                    or SYSTEM_MAIL_FROM).replace(";", ",").split(",") if a.strip()]
