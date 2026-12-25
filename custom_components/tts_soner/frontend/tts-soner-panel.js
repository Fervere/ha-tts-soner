/*
 * TTS-soner – egen side «Varsling» i Home Assistant.
 * Ingen eksterne avhengigheter. Levende verdier leses fra hass.states,
 * oppsett og logg fra websocket («tts_soner/info», «/logg», «/lagre»).
 */

const INFO_HVERT = 30000;

// Feil fra callWS kan være et objekt uten message: { code, message } eller
// { type: "result", success: false, error: { code, message } } når forbindelsen
// brytes (for eksempel når fanen har ligget i bakgrunnen). Kode 3 = forbindelsen er borte.
const FEIL_MISTET_FORBINDELSE = 3;

function feiltekst(err) {
  if (!err) return "ukjent feil";
  if (typeof err === "string") return err;
  const melding = err.message || err.error?.message;
  if (melding) return String(melding);
  const kode = err.code ?? err.error?.code;
  if (kode === FEIL_MISTET_FORBINDELSE) return "Mistet forbindelsen til Home Assistant";
  if (kode !== undefined) return `feilkode ${kode}`;
  try {
    return JSON.stringify(err);
  } catch (_e) {
    return String(err);
  }
}

function mistetForbindelse(err) {
  return (err?.code ?? err?.error?.code ?? err) === FEIL_MISTET_FORBINDELSE;
}
const MIN_PAUSE = 400;

// Alle entity_id-er i dataene fra integrasjonen: det siden viser fra hass.states.
const ENTITY_ID = /^[a-z_]+\.[a-z0-9_]+$/;
function entiteterI(data, ut = new Set()) {
  if (typeof data === "string") {
    if (ENTITY_ID.test(data)) ut.add(data);
  } else if (Array.isArray(data)) {
    for (const v of data) entiteterI(v, ut);
  } else if (data && typeof data === "object") {
    for (const [k, v] of Object.entries(data)) {
      if (ENTITY_ID.test(k)) ut.add(k);
      entiteterI(v, ut);
    }
  }
  return ut;
}

const VIEWS = { "": "oversikt", "/alarmliste": "alarmliste", "/hoyttalere": "hoyttalere", "/varsler": "varsler", "/statistikk": "statistikk", "/enhetsvakt": "enhetsvakt", "/innstillinger": "innstillinger", "/info": "info" };
const STIER = { oversikt: "", alarmliste: "/alarmliste", hoyttalere: "/hoyttalere", varsler: "/varsler", statistikk: "/statistikk", enhetsvakt: "/enhetsvakt", innstillinger: "/innstillinger", info: "/info" };
const FANER = [
  ["oversikt", "Oversikt", "mdi:view-dashboard-outline"],
  ["alarmliste", "Alarmliste", "mdi:bell-alert-outline"],
  ["hoyttalere", "Høyttalere", "mdi:speaker-multiple"],
  ["varsler", "Varsler", "mdi:history"],
  ["statistikk", "Statistikk", "mdi:chart-bar"],
  ["enhetsvakt", "Enhetsvakt", "mdi:shield-check-outline"],
  ["innstillinger", "Innstillinger", "mdi:cog-outline"],
  ["info", "Info", "mdi:book-open-variant"],
];

const PRIO = {
  info: { navn: "Info", ikon: "mdi:information-outline", klasse: "info" },
  advarsel: { navn: "Advarsel", ikon: "mdi:alert-outline", klasse: "warn" },
  alarm: { navn: "Alarm", ikon: "mdi:alarm-light-outline", klasse: "bad" },
};

const ROLLER = [
  ["", "Ikke i bruk"],
  ["felles", "Fellesareal"],
  ["soverom", "Soverom"],
  ["babyrom", "Barnerom"],
  ["gjesterom", "Gjesterom"],
  ["ekstra", "Ekstra"],
];
const ROLLE_NAVN = { felles: "Fellesareal", soverom: "Soverom", baby: "Barnerom", gjest: "Gjesterom", ekstra: "Ekstra", test: "Test" };
// Regler som holder en høyttaler stille akkurat nå, med ikon. «slått av» er ditt eget valg og vises som før.
const REGEL_IKON = [
  ["gjester", "mdi:account-group"],
  ["baby sover", "mdi:baby-carriage"],
  ["babytid", "mdi:clock-outline"],
  ["natt", "mdi:weather-night"],
  ["høyttalervarsler er av", "mdi:volume-off"],
  ["utilgjengelig", "mdi:lan-disconnect"],
];
const regelIkon = (grunn) => (REGEL_IKON.find(([k]) => (grunn || "").includes(k)) || [])[1];
const storForbokstav = (t) => (t ? t[0].toUpperCase() + t.slice(1) : t);

const BRYTERE = [
  ["varsler_pa", "Høyttalervarsler", "mdi:bullhorn"],
  ["baby_sover", "Baby sover", "mdi:baby-face-outline"],
  ["gjester", "Overnattingsgjester", "mdi:account-group"],
  ["sover_gjesterom", "Sover på gjesterommet", "mdi:bed-outline"],
  ["testmodus", "Testmodus", "mdi:test-tube"],
  ["julemodus", "Julemodus", "mdi:pine-tree"],
];

// [nøkkel, navn, undertekst, tak som bare gjelder denne]
const VOLUM = [
  ["volum_felles", "Fellesareal", "også gjesterom", [
    ["volum_natt", "Om natta, maks"],
    ["volum_baby_sover", "Når baby sover, maks"],
  ]],
  ["volum_soverom", "Soverom", "", []],
  ["volum_babyrom", "Barnerom", "", []],
  ["volum_ekstra", "Ekstra", "", []],
  ["volum_alarm", "Alarm", "", [["volum_alarm_natt", "Om natta, maks"]]],
  ["volum_test", "Test", "", []],
];

const SEKSJON_NAVN = {
  sovn: ["Søvn og nattkø", "mdi:sleep"],
  gruppe: ["Høyttalergrupper", "mdi:speaker-multiple"],
  automatikk: ["Automatikk: Baby sover, Overnattingsgjester og bortemodus", "mdi:robot-outline"],
  alarm: ["Alarm og kvittering", "mdi:alarm-light-outline"],
  volum: ["Volumgrenser", "mdi:volume-high"],
  natt: ["Natteregler: hva spiller om natta", "mdi:weather-night"],
  lyd: ["Lyd og stemme", "mdi:account-voice"],
  logg: ["Varsellogg", "mdi:history"],
  jul: ["Julemodus: meldingene skrives om av en språkmodell", "mdi:pine-tree"],
  enhetsvakt: ["Enhetsvakt", "mdi:shield-check-outline"],
};

// Fanene der bare administratorer kan endre noe, og knappene som bare viser ting.
const KUN_ADMIN_FANER = new Set(["innstillinger", "enhetsvakt"]);
const LESE_HANDLINGER = new Set(["fane", "ev-apne", "ev-filter", "ev-meny", "oppdater", "info-del"]);

// Enhetsvakten: kategoriene i samme rekkefølge som i integrasjonen.
const EV_KAT = [
  ["sikkerhet", "Sikkerhetsutstyr", "mdi:smoke-detector-variant", "Røykvarslere, gass, CO, vannlekkasje og låser som mister kontakten."],
  ["problem", "Problem-sensorer", "mdi:alert-circle-outline", "Sensorer som melder problem, f.eks. papirstopp, feil på støvsugeren eller utdatert backup."],
  ["tjeneste", "Tjenester", "mdi:server-network", "Tjenester i Uptime Kuma som er nede."],
  ["frakoblet", "Frakoblet utstyr", "mdi:lan-disconnect", "Alt annet som er utilgjengelig, f.eks. en sensor med tomt batteri."],
];
const EV_NAVN = Object.fromEntries(EV_KAT.map(([k, navn, ikon]) => [k, { navn, ikon }]));
const EV_UNNTAK = { sensor: "ev_unntak", enhet: "ev_unntak_enheter", omrade: "ev_unntak_omrader", integrasjon: "ev_unntak_integrasjoner" };
const EV_MODUS = [["straks", "Straks"], ["daglig", "Daglig samlemelding"], ["av", "Av"]];

const PERIODER = [
  [1, "Siste døgn"],
  [7, "Siste uke"],
  [30, "Siste 30 dager"],
  [0, "Alt"],
];

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const klokke = (iso) => {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleTimeString("nb-NO", { hour: "2-digit", minute: "2-digit" });
};

const dato = (iso) => {
  if (!iso) return "";
  const d = new Date(iso);
  const idag = new Date();
  const igar = new Date(Date.now() - 86400000);
  if (d.toDateString() === idag.toDateString()) return `I dag ${klokke(iso)}`;
  if (d.toDateString() === igar.toDateString()) return `I går ${klokke(iso)}`;
  return `${d.toLocaleDateString("nb-NO", { day: "numeric", month: "short" })} ${klokke(iso)}`;
};

// «45 s», «12 min», «2 t 5 min», «3 d 4 t».
const varighet = (sek) => {
  if (sek === null || sek === undefined) return "";
  if (sek < 60) return `${sek} s`;
  const min = Math.round(sek / 60);
  if (min < 60) return `${min} min`;
  const t = Math.floor(min / 60);
  if (t < 24) return `${t} t${min % 60 ? ` ${min % 60} min` : ""}`;
  const d = Math.floor(t / 24);
  return `${d} d${t % 24 ? ` ${t % 24} t` : ""}`;
};

const mottakerNavn = (id) => {
  const navn = String(id).replace(/^mobile_app_/, "").replace(/_/g, " ").trim();
  return navn ? navn[0].toUpperCase() + navn.slice(1) : id;
};

const OS_NAVN = { android: "Android", ios: "iPhone" };

const PRIO_REKKE = ["info", "advarsel", "alarm"];

function lydNavn(lyd) {
  const s = String(lyd).replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

function motorNavn(motor) {
  const m = String(motor || "").replace(/^tts\./, "");
  if (m.startsWith("edge_tts")) return "Microsoft Edge";
  if (m.startsWith("piper")) return "Piper (lokal)";
  if (m.startsWith("google_translate")) return "Google Translate";
  if (m.startsWith("home_assistant_cloud") || m === "cloud") return "Home Assistant Cloud";
  return m || "?";
}

class TtsSonerPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._info = null;
    this._feil = null;
    this._view = "oversikt";
    this._roller = null; // utkast for Høyttalere-fanen
    this._rollerEndret = false;
    this._utkast = {}; // nøkkel -> verdi for Innstillinger-fanen
    this._lagrer = false;
    this._logg = null;
    this._filter = { prio: new Set(["info", "advarsel", "alarm"]), sok: "", dager: 7 };
    this._sok = "";
    this._bareValgte = false;
    this._send = { melding: "", prioritet: "info", tts: true, push: false, kvittering: false };
    this._apen = new Set();
    // Volum er låst til man trykker på hengelåsen, så det ikke endres ved et uhell.
    this._volumApen = false;
    this._volumHoldt = {}; // verdier som dras eller lagres: vises til Home Assistant har dem
    this._volumTimer = null;
    // Under Innstillinger er kortene lukket hver gang siden åpnes; disse er åpnet nå.
    this._apneInnst = new Set();
    this._evFilter = "alle";
    this._alFilter = { prio: "alle", ukvittert: false };
    this._evSok = "";
    this._evMeny = null;
    this._lukket = new Set();
    try {
      this._lukket = new Set(JSON.parse(localStorage.getItem("tts_soner_lukket") || "[]"));
    } catch (_e) {
      this._lukket = new Set();
    }
    this._infoApen = new Set(["slik"]);
    this._stat = { dager: 7, data: null, feil: null, prio: new Set(PRIO_REKKE) };
    this._tts = { motorer: null, henter: false, stemmer: {}, henterStemmer: new Set() };
    this._provPa = null;
    this._prover = null;
    this._entSok = {};
    this._melding = null;
  }

  // ---------------------------------------------------------------- HA-egenskaper

  set hass(hass) {
    const forst = !this._hass;
    const gammel = this._hass;
    this._hass = hass;
    if (forst) {
      this._hentInfo();
      if (this._view === "varsler") this._hentLogg();
      if (this._view === "statistikk") this._hentStat();
      // Ikke spør mens fanen ligger i bakgrunnen: vi henter når den vises igjen
      this._timer = setInterval(() => !document.hidden && this._hentInfo(), INFO_HVERT);
    }
    // Hent på nytt når noe viktig endrer seg: nytt varsel, alarm, nattkø.
    const e = this._info?.entities || {};
    for (const nokkel of ["sist_varslet", "aktiv_alarm", "nattko", "alarmliste"]) {
      const id = e[nokkel];
      if (id && gammel && gammel.states[id]?.last_updated !== hass.states[id]?.last_updated) {
        this._hentInfo();
        if (nokkel === "sist_varslet" && this._view === "varsler") this._hentLogg();
        if (nokkel === "sist_varslet" && this._view === "statistikk") {
          // Målingen lagres når høyttalerne har startet, litt etter selve varselet.
          clearTimeout(this._statTimer);
          this._statTimer = setTimeout(() => this._hentStat(), 12000);
        }
        break;
      }
    }
    // Tegn bare på nytt når noe siden viser, er endret. Ellers ville hver eneste
    // endring i huset (sensorer, lys …) tegnet hele siden på nytt.
    if (!gammel || this._trengerTegning(gammel, hass)) this._planlegg();
  }

  _trengerTegning(gammel, hass) {
    // Innstillinger har søk i alle entiteter, og bruker og språk kan endres.
    if (!this._folgte || this._view === "innstillinger") return true;
    if (gammel.user !== hass.user || gammel.language !== hass.language) return true;
    for (const id of this._folgte) {
      if (gammel.states[id] !== hass.states[id]) return true;
    }
    return false;
  }

  get hass() {
    return this._hass;
  }

  set narrow(verdi) {
    this._narrow = verdi;
    this._planlegg();
  }

  set panel(verdi) {
    this._panel = verdi;
  }

  set route(verdi) {
    const view = VIEWS[(verdi?.path || "").replace(/\/$/, "")] || "oversikt";
    if (view !== this._view) {
      this._view = view;
      this._nyView = true;
      if (view === "varsler") this._hentLogg();
      if (view === "statistikk") this._hentStat();
      this._planlegg(true);
    }
  }

  connectedCallback() {
    if (!this._bundet) this._bind();
    if (!this._vedSynlig) {
      this._vedSynlig = () => {
        if (!document.hidden) this._hentInfo();
      };
    }
    document.addEventListener("visibilitychange", this._vedSynlig);
  }

  disconnectedCallback() {
    if (this._vedSynlig) document.removeEventListener("visibilitychange", this._vedSynlig);
    this._sluttAVente();
    clearInterval(this._timer);
    clearTimeout(this._provIgjen);
    clearTimeout(this._volumTimer);
    this._volumApen = false;
    this._timer = null;
    this._hass = null;
  }

  // ---------------------------------------------------------------- data

  async _hentInfo() {
    if (!this._hass) return;
    try {
      const svar = await this._hass.callWS({ type: "tts_soner/info" });
      if (!svar.entry && svar.reloading) {
        // Integrasjonen lastes på nytt (f.eks. etter Lagre). Behold det vi har og prøv igjen.
        this._lasterPaNytt = true;
        clearTimeout(this._provIgjen);
        this._provIgjen = setTimeout(() => this._hentInfo(), 1000);
        this._planlegg(true);
        return;
      }
      this._lasterPaNytt = false;
      this._info = svar.entry;
      this._folgte = this._info ? entiteterI(this._info) : null;
      this._hentet = true;
      this._feil = null;
      if (this._info && !this._rollerEndret) this._roller = this._rollerFraInfo();
    } catch (err) {
      if (mistetForbindelse(err)) {
        // Forbindelsen kommer tilbake av seg selv: behold det vi har og hent da
        this._ventPaForbindelse();
      } else {
        this._feil = feiltekst(err);
      }
    }
    this._planlegg(true);
  }

  _ventPaForbindelse() {
    const conn = this._hass?.connection;
    if (!conn || this._venterConn) return;
    this._venterConn = conn;
    this._vedKlar = () => {
      this._sluttAVente();
      this._hentInfo();
      if (this._view === "varsler") this._hentLogg();
      if (this._view === "statistikk") this._hentStat();
    };
    conn.addEventListener("ready", this._vedKlar);
  }

  _sluttAVente() {
    if (this._venterConn && this._vedKlar) this._venterConn.removeEventListener("ready", this._vedKlar);
    this._venterConn = null;
    this._vedKlar = null;
  }

  async _hentLogg() {
    if (!this._hass) return;
    const f = this._filter;
    try {
      const melding = { type: "tts_soner/logg", prioritet: [...f.prio], antall: 300 };
      if (f.sok) melding.sok = f.sok;
      if (f.dager) melding.dager = f.dager;
      const svar = await this._hass.callWS(melding);
      this._logg = svar.varsler;
    } catch (err) {
      this._logg = [];
      this._vis(feiltekst(err), true);
    }
    this._planlegg(true);
  }

  _rollevolum(rolle) {
    const nokkel = { felles: "volum_felles", gjesterom: "volum_felles", soverom: "volum_soverom", babyrom: "volum_babyrom", ekstra: "volum_ekstra" }[rolle];
    const st = nokkel ? this._state(nokkel) : null;
    const v = st ? Number(st.state) : NaN;
    return Number.isFinite(v) ? Math.round(v) : "";
  }

  _rollerFraInfo() {
    const v = this._info.values;
    const roller = {};
    for (const [rolle] of ROLLER.slice(1)) for (const e of v[rolle] || []) roller[e] = rolle;
    const tester = new Set(v.testhoyttalere || []);
    if (v.testhoyttaler) tester.add(v.testhoyttaler);
    return { roller, tester, alarm: new Set(v.alarm_liste || []) };
  }

  _state(nokkel) {
    const id = this._info?.entities?.[nokkel];
    return id ? this._hass?.states[id] : undefined;
  }

  _entity(nokkel) {
    return this._info?.entities?.[nokkel];
  }

  async _kall(domene, tjeneste, data = {}, mal = undefined) {
    try {
      await this._hass.callService(domene, tjeneste, data, mal);
      return true;
    } catch (err) {
      this._vis(feiltekst(err), true);
      return false;
    }
  }

  async _lagre(endringer, tekst = "Lagret", lasterPaNytt = true) {
    if (this._lagrer) return false;
    this._lagrer = true;
    this._planlegg(true);
    try {
      await this._hass.callWS({ type: "tts_soner/lagre", endringer });
      this._vis(lasterPaNytt ? `${tekst}. Integrasjonen lastes på nytt …` : tekst);
      setTimeout(() => this._hentInfo(), lasterPaNytt ? 1500 : 300);
      return true;
    } catch (err) {
      this._vis(feiltekst(err), true);
      return false;
    } finally {
      this._lagrer = false;
      this._planlegg(true);
    }
  }

  _vis(tekst, feil = false) {
    this._melding = { tekst, feil };
    clearTimeout(this._meldingTimer);
    this._meldingTimer = setTimeout(() => {
      this._melding = null;
      this._planlegg(true);
    }, feil ? 7000 : 3500);
    this._planlegg(true);
  }

  async _hentStat(nullstill = false) {
    if (!this._hass) return;
    try {
      const melding = { type: "tts_soner/statistikk", dager: this._stat.dager };
      if (this._stat.prio.size < PRIO_REKKE.length) melding.prioritet = [...this._stat.prio];
      if (nullstill) melding.nullstill = true;
      this._stat.data = await this._hass.callWS(melding);
      this._stat.feil = null;
    } catch (err) {
      this._stat.feil = feiltekst(err);
    }
    this._planlegg(true);
  }

  _naviger(view) {
    if (view === this._view) return;
    const base = `/${this._panel?.url_path || "varsling"}`;
    history.pushState(null, "", `${base}${STIER[view]}`);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  }

  _merInfo(entityId) {
    if (!entityId) return;
    this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true }));
  }

  // ---------------------------------------------------------------- hendelser

  _bind() {
    this._bundet = true;
    const rot = this.shadowRoot;
    rot.addEventListener("click", (ev) => this._klikk(ev));
    rot.addEventListener("change", (ev) => this._endring(ev));
    rot.addEventListener("input", (ev) => this._skriv(ev));
  }

  async _klikk(ev) {
    const el = ev.target.closest("[data-action]");
    if (!el) return;
    const a = el.dataset.action;
    const d = el.dataset;
    switch (a) {
      case "fane":
        if (d.til === "ev") {
          this._hoppTil = "ev-innstillinger";
          this._apneInnst.add("innstillinger:Enhetsvakt");
          this._apneInnst.add("innstillinger:Enhetsvakt: hva den passer på");
        }
        this._naviger(d.view);
        break;
      case "bryter": {
        const id = this._entity(d.key);
        if (id) await this._kall("switch", "toggle", {}, { entity_id: id });
        break;
      }
      case "mer":
        this._merInfo(d.entity || this._entity(d.key));
        break;
      case "kvitter":
        await this._kall("tts_soner", "kvitter", d.id ? { alarm_id: d.id } : {});
        this._hentInfo();
        break;
      case "stille":
        await this._kall("tts_soner", "stille", d.id ? { alarm_id: d.id } : {});
        this._hentInfo();
        break;
      case "knapp": {
        const id = this._entity(d.key);
        if (id) await this._kall("button", "press", {}, { entity_id: id });
        if (d.key === "spill_nattko") setTimeout(() => this._hentInfo(), 800);
        break;
      }
      case "slett-nattko": {
        const id = this._entity("nattko");
        if (id) await this._kall("todo", "remove_item", { item: d.uid }, { entity_id: id });
        this._hentInfo();
        break;
      }
      case "send":
        await this._sendTest();
        break;
      case "test-push":
        await this._kall("tts_soner", "varsle", {
          message: "Test fra Varsling-siden",
          mottakere: [d.id],
          varsle_tts: false,
          lagre: false,
        });
        this._vis(`Testvarsel sendt til ${mottakerNavn(d.id)}`);
        break;
      case "prio": {
        const p = d.prio;
        const sett = this._filter.prio;
        if (sett.has(p) && sett.size > 1) sett.delete(p);
        else sett.add(p);
        this._hentLogg();
        break;
      }
      case "slett-varsel":
      case "slett-viste": {
        const ider = a === "slett-varsel" ? [d.id] : (this._logg || []).map((v) => v.id);
        const nokkel = a === "slett-varsel" ? d.id : "alle";
        if (this._slettKlar !== nokkel) {
          // Første trykk: be om bekreftelse. Glemmes etter noen sekunder.
          this._slettKlar = nokkel;
          clearTimeout(this._slettTimer);
          this._slettTimer = setTimeout(() => { this._slettKlar = null; this._tegn(); }, 5000);
          this._tegn();
          break;
        }
        this._slettKlar = null;
        try {
          const svar = await this._hass.callWS({ type: "tts_soner/slett_varsler", ider });
          this._logg = (this._logg || []).filter((v) => !ider.includes(v.id));
          this._vis(`Slettet ${svar.slettet} ${svar.slettet === 1 ? "varsel" : "varsler"}`);
        } catch (err) {
          this._vis(feiltekst(err), true);
        }
        this._tegn();
        break;
      }
      case "apne": {
        if (this._apen.has(d.id)) this._apen.delete(d.id);
        else this._apen.add(d.id);
        this._planlegg(true);
        break;
      }
      case "fjern-hoyttaler": {
        const r = this._roller;
        delete r.roller[d.entity];
        r.tester.delete(d.entity);
        r.alarm.delete(d.entity);
        this._rollerEndret = true;
        this._planlegg(true);
        break;
      }
      case "mer-info":
        this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId: d.entity }, bubbles: true, composed: true }));
        break;
      case "prov": {
        await this._spillProve(d);
        break;
      }
      case "stat-dager":
        this._stat.dager = Number(d.dager);
        this._hentStat();
        break;
      case "stat-prio": {
        const sett = this._stat.prio;
        if (sett.has(d.prio) && sett.size > 1) sett.delete(d.prio);
        else sett.add(d.prio);
        this._hentStat();
        break;
      }
      case "stat-alle":
        this._stat.alle = !this._stat.alle;
        this._planlegg(true);
        break;
      case "stat-nullstill":
        if (this._stat.bekreft) {
          this._stat.bekreft = false;
          await this._hentStat(true);
          this._vis("Statistikken er nullstilt");
        } else {
          this._stat.bekreft = true;
          this._planlegg(true);
        }
        break;
      case "info-del": {
        if (this._infoApen.has(d.del)) this._infoApen.delete(d.del);
        else this._infoApen.add(d.del);
        this._planlegg(true);
        break;
      }
      case "kopier": {
        const tekst = this._eksempler?.[Number(d.nr)] ?? "";
        try {
          await navigator.clipboard.writeText(tekst);
          this._vis("Kopiert");
        } catch (_e) {
          this._vis("Kunne ikke kopiere. Merk teksten og kopier selv.", true);
        }
        break;
      }
      case "lagre-roller":
        await this._lagreRoller();
        break;
      case "angre-roller":
        this._rollerEndret = false;
        this._roller = this._rollerFraInfo();
        this._planlegg(true);
        break;
      case "lagre-seksjon":
        await this._lagreSeksjon(d.seksjon);
        break;
      case "angre-seksjon":
        this._angreSeksjon(d.seksjon);
        break;
      case "fjern-entitet": {
        const verdi = this._verdi(d.key);
        this._utkast[d.key] = Array.isArray(verdi) ? verdi.filter((e) => e !== d.entity) : "";
        this._planlegg(true);
        break;
      }
      case "velg-entitet": {
        if (this._finnFelt(d.key)?.type === "entity") {
          this._utkast[d.key] = d.entity;
        } else {
          const liste = [...(this._verdi(d.key) || [])];
          if (!liste.includes(d.entity)) liste.push(d.entity);
          this._utkast[d.key] = liste;
        }
        this._entSok[d.key] = "";
        this._planlegg(true);
        break;
      }
      case "mottaker": {
        const valgte = new Set(this._verdi("mottakere"));
        if (valgte.has(d.id)) valgte.delete(d.id);
        else valgte.add(d.id);
        this._utkast.mottakere = [...valgte];
        this._planlegg(true);
        break;
      }
      case "multi": {
        const valgte = new Set(this._verdi(d.key) || []);
        if (valgte.has(d.value)) valgte.delete(d.value);
        else valgte.add(d.value);
        this._utkast[d.key] = [...valgte];
        this._planlegg(true);
        break;
      }
      case "volum-las":
        this._settVolumApen(!this._volumApen);
        break;
      case "kort-sammenlegg":
        // Klikk på knapper og felt i overskriften skal ikke legge sammen kortet.
        if (ev.target.closest("input, select, textarea, a, button") && !ev.target.closest("button.sammenlegg")) break;
        this._settLukket(d.kort);
        break;
      case "ev-mottaker": {
        const valgte = new Set(this._verdi("ev_mottakere") || []);
        if (valgte.has(d.id)) valgte.delete(d.id);
        else valgte.add(d.id);
        this._utkast.ev_mottakere = [...valgte];
        this._planlegg(true);
        break;
      }
      case "ev-meny":
        this._evMeny = d.nokkel || null;
        this._tegn();
        break;
      case "ev-filter":
        this._evFilter = d.filter;
        this._tegn();
        break;
      case "al-filter":
        this._alFilter.prio = d.prio;
        this._tegn();
        break;
      case "al-hist":
        if (this._apen.has(d.id)) this._apen.delete(d.id);
        else this._apen.add(d.id);
        this._tegn();
        break;
      case "al-ukvittert":
        this._alFilter.ukvittert = !this._alFilter.ukvittert;
        this._tegn();
        break;
      case "ev-ignorer":
        this._evMeny = null;
        await this._evUnntak(d.type || "sensor", (d.ids || "").split(",").filter(Boolean), true);
        break;
      case "ev-ta-med":
        await this._evUnntak(d.type || "sensor", [d.id], false);
        break;
      case "ev-samle":
        await this._evSamle(d.alle === "1");
        break;
      case "ev-apne":
        if (d.enhet) {
          history.pushState(null, "", `/config/devices/device/${d.enhet}`);
          window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
        } else this._merInfo(d.entity);
        break;
      case "oppdater":
        this._hentInfo();
        if (this._view === "varsler") this._hentLogg();
        break;
      default:
        break;
    }
  }

  async _endring(ev) {
    const el = ev.target;
    const d = el.dataset;
    switch (d.change) {
      case "volum": {
        if (!this._volumApen) break;
        // Les verdien før siden tegnes på nytt: tegningen kan sette slideren tilbake.
        const verdi = Number(el.value);
        this._holdVolum(d.key, verdi);
        this._settVolumApen(true);
        const id = this._entity(d.key);
        const ok = id && (await this._kall("number", "set_value", { value: verdi }, { entity_id: id }));
        // Flyttet igjen mens vi ventet? Da gjelder den nye verdien.
        if (this._volumHoldt[d.key]?.verdi === verdi) this._holdVolum(d.key, verdi, ok ? 2000 : 0);
        break;
      }
      case "tid": {
        const id = this._entity(d.key);
        if (id && el.value) await this._kall("time", "set_value", { time: `${el.value}:00` }, { entity_id: id });
        break;
      }
      case "hoyttaler": {
        const id = this._entity(`hoyttaler_${d.entity}`);
        if (id) await this._kall("switch", el.checked ? "turn_on" : "turn_off", {}, { entity_id: id });
        break;
      }
      case "med-i-test": {
        const v = this._info.values;
        const tester = new Set(v.testhoyttalere || []);
        if (v.testhoyttaler) tester.add(v.testhoyttaler);
        if (el.checked) tester.add(d.entity);
        else tester.delete(d.entity);
        v.testhoyttalere = [...tester];
        v.testhoyttaler = null;
        await this._lagre({ testhoyttalere: [...tester], testhoyttaler: "" }, "Testen er oppdatert", false);
        break;
      }
      case "rolle":
        this._settRolle(d.entity, el.value);
        break;
      case "test-hoyttaler": {
        // Lagres med en gang, uten at integrasjonen lastes på nytt.
        const r = this._roller;
        if (el.checked) r.tester.add(d.entity);
        else r.tester.delete(d.entity);
        const v = this._info.values;
        v.testhoyttalere = [...r.tester];
        v.testhoyttaler = null;
        await this._lagre({ testhoyttalere: [...r.tester], testhoyttaler: "" }, el.checked ? "Med i testen" : "Tatt ut av testen", false);
        break;
      }
      case "info-volum": {
        const vol = { ...(this._info.values.info_volum || {}) };
        const tekst = String(el.value).trim();
        if (tekst === "") delete vol[d.entity];
        else {
          const n = Math.round(Number(tekst));
          if (!Number.isFinite(n)) break;
          vol[d.entity] = Math.min(100, Math.max(0, n));
        }
        this._info.values.info_volum = vol;
        await this._lagre({ info_volum: vol }, tekst === "" ? "Bruker rollens volum" : "Info-volum lagret", false);
        break;
      }
      case "alarm-hoyttaler": {
        const r = this._roller;
        if (el.checked) r.alarm.add(d.entity);
        else r.alarm.delete(d.entity);
        this._info.values.alarm_liste = [...r.alarm];
        await this._lagre({ alarm_liste: [...r.alarm] }, el.checked ? "Brukes ved alarm" : "Tatt ut av alarm", false);
        break;
      }
      case "bare-valgte":
        this._bareValgte = el.checked;
        this._planlegg(true);
        break;
      case "periode":
        this._filter.dager = Number(el.value);
        this._hentLogg();
        break;
      case "felt":
        this._utkast[d.key] = el.type === "checkbox" ? el.checked : el.value;
        this._planlegg(true);
        break;
      case "lyd-motor": {
        // Ny motor: språk og stemme fra den gamle passer ikke lenger.
        this._utkast[d.key] = el.value;
        this._utkast[d.sprak] = "";
        this._utkast[d.stemme] = "";
        this._planlegg(true);
        break;
      }
      case "lyd-stemme": {
        this._utkast[d.key] = el.value;
        // Stemmen hører til et språk: lagre språket vi viste stemmene for.
        if (el.value && !this._verdi(d.sprak) && d.lista) this._utkast[d.sprak] = d.lista;
        this._planlegg(true);
        break;
      }
      case "stemme-prio": {
        const sett = new Set(this._verdi("reserve_direkte") || []);
        if (el.value === "reserve") sett.add(d.prio);
        else sett.delete(d.prio);
        this._utkast.reserve_direkte = PRIO_REKKE.filter((p) => sett.has(p));
        this._planlegg(true);
        break;
      }
      case "reserve-treg":
        this._utkast.reserve_sekunder = el.checked ? 8 : 0;
        this._planlegg(true);
        break;
      case "prov-pa":
        this._provPa = el.value;
        break;
      case "send":
        this._send[d.key] = el.type === "checkbox" ? el.checked : el.value;
        break;
      default:
        break;
    }
  }

  _skriv(ev) {
    const el = ev.target;
    const d = el.dataset;
    if (d.input === "sok-hoyttaler") {
      this._sok = el.value;
      this._planlegg();
    } else if (d.input === "sok-logg") {
      clearTimeout(this._sokTimer);
      this._sokTimer = setTimeout(() => {
        this._filter.sok = el.value.trim();
        this._hentLogg();
      }, 350);
    } else if (d.input === "entitet-sok") {
      this._entSok[d.key] = el.value;
      this._planlegg(true);
    } else if (d.input === "ev-sok") {
      this._evSok = el.value;
      this._planlegg();
    } else if (d.input === "send") {
      this._send[d.key] = el.value;
    } else if (d.input === "volum-vis") {
      const maks = Number(d.maks ?? 100);
      if (Number(el.value) > maks) el.value = String(maks);
      el.style.setProperty("--v", `${el.value}%`);
      const vis = this.shadowRoot.getElementById(`vis-${d.key}`);
      if (vis) vis.textContent = `${el.value} %`;
      this._holdVolum(d.key, Number(el.value));
    }
  }

  // ---------------------------------------------------------------- handlinger

  async _sendTest() {
    const s = this._send;
    if (!s.melding.trim()) {
      this._vis("Skriv en melding først", true);
      return;
    }
    const ok = await this._kall("tts_soner", "varsle", {
      message: s.melding.trim(),
      prioritet: s.prioritet,
      varsle_tts: !!s.tts,
      push: !!s.push,
      kvittering: !!s.kvittering && s.prioritet !== "info",
    });
    if (ok) {
      this._vis("Sendt");
      this._send.melding = "";
      const felt = this.shadowRoot.getElementById("send-melding");
      if (felt) felt.value = "";
    }
  }

  async _evUnntak(type, ider, leggTil) {
    const nokkel = EV_UNNTAK[type] || "ev_unntak";
    const liste = new Set(this._verdi(nokkel) || []);
    for (const id of ider) leggTil ? liste.add(id) : liste.delete(id);
    const ny = [...liste].sort();
    if (await this._lagre({ [nokkel]: ny }, leggTil ? "Ignoreres fra nå" : "Tatt med igjen", false)) {
      delete this._utkast[nokkel];
      this._info.values[nokkel] = ny;
      setTimeout(() => this._hentInfo(), 1500);
    }
  }

  async _evSamle(alle) {
    try {
      const svar = await this._hass.callWS({
        type: "call_service", domain: "tts_soner", service: "enhetsvakt_samlemelding",
        service_data: { alle }, return_response: true,
      });
      const r = svar?.response || {};
      this._vis(r.sendt ? `Samlemelding sendt (${r.nye} ${r.nye === 1 ? "enhet" : "enheter"})` : "Ingen nye feil å melde");
    } catch (err) {
      this._vis(feiltekst(err), true);
    }
    setTimeout(() => this._hentInfo(), 500);
  }

  _settRolle(entity, rolle) {
    if (rolle) this._roller.roller[entity] = rolle;
    else delete this._roller.roller[entity];
    this._rollerEndret = true;
    this._planlegg(true);
  }

  async _lagreRoller() {
    const r = this._roller;
    const endringer = { felles: [], soverom: [], babyrom: [], gjesterom: [], ekstra: [] };
    for (const [entity, rolle] of Object.entries(r.roller)) endringer[rolle].push(entity);
    endringer.testhoyttalere = [...r.tester];
    endringer.testhoyttaler = "";
    endringer.alarm_liste = [...r.alarm];
    if (await this._lagre(endringer, "Høyttalerne er lagret")) this._rollerEndret = false;
  }

  _finnFelt(nokkel) {
    for (const s of this._info?.sections || []) for (const f of s.fields) if (f.key === nokkel) return f;
    return null;
  }

  _seksjonNokler(navn) {
    if (navn === "push") return ["mottakere"];
    const s = (this._info?.sections || []).find((x) => x.name === navn);
    return s ? s.fields.map((f) => f.key) : [];
  }

  _verdi(nokkel) {
    return nokkel in this._utkast ? this._utkast[nokkel] : this._info?.values?.[nokkel];
  }

  _seksjonEndret(navn) {
    return this._seksjonNokler(navn).some((k) => k in this._utkast);
  }

  async _lagreSeksjon(navn) {
    const endringer = {};
    for (const k of this._seksjonNokler(navn)) if (k in this._utkast) endringer[k] = this._utkast[k];
    if (!Object.keys(endringer).length) return;
    const direkte = navn === "lyd" || navn === "enhetsvakt";
    if (await this._lagre(endringer, "Lagret", !direkte)) for (const k of Object.keys(endringer)) delete this._utkast[k];
  }

  _angreSeksjon(navn) {
    for (const k of this._seksjonNokler(navn)) delete this._utkast[k];
    this._planlegg(true);
  }

  // ---------------------------------------------------------------- tegning

  _planlegg(straks = false) {
    if (this._ramme) return;
    const vent = straks ? 0 : Math.max(0, MIN_PAUSE - (Date.now() - (this._sist || 0)));
    this._ramme = setTimeout(() => {
      this._ramme = null;
      this._sist = Date.now();
      this._tegn();
    }, vent);
  }

  _tegn() {
    if (!this._hass) return;
    const e = this._info;
    let innhold;
    // Har vi data fra før, vises de videre: feilen står bare øverst
    const feil = this._feil && !e;
    if (feil) innhold = `<div class="kort feil">Kunne ikke hente data: ${esc(this._feil)}</div>`;
    else if (!e && this._hentet) innhold = this._ikkeSattOpp();
    else if (!e) innhold = `<div class="laster">Laster …</div>`;
    else if (this._view === "hoyttalere") innhold = this._hoyttalerFane();
    else if (this._view === "varsler") innhold = this._varselFane();
    else if (this._view === "innstillinger") innhold = this._innstillingFane();
    else if (this._view === "info") innhold = this._infoFane();
    else if (this._view === "statistikk") innhold = this._statistikkFane();
    else if (this._view === "enhetsvakt") innhold = this._enhetsvaktFane();
    else if (this._view === "alarmliste") innhold = this._alarmlisteFane();
    else innhold = this._oversikt();
    if (e) innhold = this._sammenleggbar(innhold);
    if (e && this._feil) innhold = `<div class="kort feil">Kunne ikke oppdatere: ${esc(this._feil)}</div>${innhold}`;
    const kunLese = e && !this._erAdmin() && KUN_ADMIN_FANER.has(this._view);
    if (kunLese) {
      innhold = `<div class="kort kun-lese-info"><ha-icon icon="mdi:lock-outline"></ha-icon><span>Du kan se innstillingene, men bare en administrator kan endre dem.</span></div>${innhold}`;
    }

    const faner = e
      ? `<nav class="faner">${FANER.map(
          ([v, navn, ikon]) =>
            `<button class="fane ${v === this._view ? "aktiv" : ""}" data-action="fane" data-view="${v}"><ha-icon icon="${ikon}"></ha-icon><span>${navn}</span>${v === "alarmliste" ? this._alarmTeller() : ""}</button>`,
        ).join("")}</nav>`
      : "";
    const melding = this._melding
      ? `<div class="toast ${this._melding.feil ? "feil" : ""}">${esc(this._melding.tekst)}</div>`
      : this._lasterPaNytt
        ? `<div class="toast">Laster på nytt …</div>`
        : "";
    const html = `
      <div class="toolbar">
        <ha-menu-button></ha-menu-button>
        <div class="tittel">Varsling</div>
        ${e ? this._toppChips() : ""}
        <button class="ikon-knapp" data-action="oppdater" title="Oppdater"><ha-icon icon="mdi:refresh"></ha-icon></button>
      </div>
      ${faner}
      <div class="innhold">${innhold}</div>
      ${melding}`;

    let rot = this.shadowRoot.getElementById("rot");
    if (!rot) {
      this.shadowRoot.innerHTML = `<style>${CSS}</style><div id="rot"></div>`;
      rot = this.shadowRoot.getElementById("rot");
    }
    const ny = document.createElement("template");
    ny.innerHTML = html;
    morph(rot, ny.content);
    if (kunLese) this._lasFelt();
    if (this._nyView) {
      this._nyView = false;
      window.scrollTo(0, 0);
    }
    if (this._hoppTil && this._view === "innstillinger") {
      const mal = this.shadowRoot.getElementById(this._hoppTil);
      if (mal) {
        this._hoppTil = null;
        mal.scrollIntoView({ block: "start" });
      }
    }
    const meny = this.shadowRoot.querySelector("ha-menu-button");
    if (meny) {
      meny.hass = this._hass;
      meny.narrow = this._narrow;
    }
  }

  _erAdmin() {
    // Ukjent bruker regnes som administrator: integrasjonen sjekker uansett selv.
    return this._hass?.user?.is_admin !== false;
  }

  // For brukere som ikke er administrator: alt som endrer oppsettet, er låst.
  _lasFelt() {
    const innhold = this.shadowRoot.querySelector(".innhold");
    if (!innhold) return;
    for (const el of innhold.querySelectorAll("input, select, textarea, button")) {
      if (el.tagName === "BUTTON" && LESE_HANDLINGER.has(el.dataset.action)) continue;
      if (el.dataset.change === "ev-sok" || el.dataset.input === "ev-sok") continue;
      el.disabled = true;
    }
  }

  // Alle kort med overskrift kan legges sammen. Valget huskes i nettleseren.
  _sammenleggbar(html) {
    return html.replace(/<section class="kort([^"]*)"([^>]*)>(\s*)<header>([\s\S]*?)<\/header>/g, (hele, klasse, attr, mellom, hode) => {
      const tittel = (hode.match(/<h2>([\s\S]*?)<\/h2>/) || [])[1];
      if (!tittel) return hele;
      const id = `${this._view}:${tittel.replace(/<[^>]+>/g, "").trim()}`;
      const lukket = this._view === "innstillinger" ? !this._apneInnst.has(id) : this._lukket.has(id);
      return `<section class="kort${klasse}${lukket ? " lukket" : ""}"${attr}>${mellom}<header class="sammenlegg" data-action="kort-sammenlegg" data-kort="${esc(id)}" title="${lukket ? "Vis" : "Legg sammen"}">${hode}<ha-icon class="pil" icon="${lukket ? "mdi:chevron-down" : "mdi:chevron-up"}"></ha-icon></header>`;
    });
  }

  // Vis verdien brukeren har valgt, ikke den gamle, mens slideren dras og lagres.
  _holdVolum(key, verdi, ms = 10000) {
    clearTimeout(this._volumHoldt[key]?.timer);
    const timer = setTimeout(() => {
      delete this._volumHoldt[key];
      this._planlegg();
    }, ms);
    this._volumHoldt[key] = { verdi, timer };
  }

  _settVolumApen(apen) {
    clearTimeout(this._volumTimer);
    this._volumApen = apen;
    if (apen) this._volumTimer = setTimeout(() => this._settVolumApen(false), 60000);
    this._tegn();
  }

  _settLukket(id) {
    if (id.startsWith("innstillinger:")) {
      if (this._apneInnst.has(id)) this._apneInnst.delete(id);
      else this._apneInnst.add(id);
      this._tegn();
      return;
    }
    if (this._lukket.has(id)) this._lukket.delete(id);
    else this._lukket.add(id);
    try {
      localStorage.setItem("tts_soner_lukket", JSON.stringify([...this._lukket]));
    } catch (_e) {
      // Nettleseren lagrer ikke: valget gjelder til siden lukkes.
    }
    this._tegn();
  }

  _ikkeSattOpp() {
    return `<div class="kort"><h2>TTS-soner er ikke satt opp</h2><p>Gå til Innstillinger → Enheter og tjenester → Legg til integrasjon → TTS-soner.</p></div>`;
  }

  _toppChips() {
    const modus = this._state("modus")?.state;
    const alarm = this._state("aktiv_alarm")?.state === "on";
    const sover = this._info?.asleep;
    const chips = [];
    if (alarm) chips.push(`<span class="chip bad"><ha-icon icon="mdi:alarm-light"></ha-icon>Alarm</span>`);
    if (modus) chips.push(`<span class="chip">${esc(modus)}</span>`);
    if (sover) chips.push(`<span class="chip"><ha-icon icon="mdi:sleep"></ha-icon>Sover</span>`);
    return `<div class="chips">${chips.join("")}</div>`;
  }

  // ------------------------------------------------------------ fane: oversikt

  _komIGang() {
    const v = this._info.values;
    const valgt = ["felles", "soverom", "babyrom", "gjesterom", "ekstra"].some((k) => (v[k] || []).length);
    const mottakere = (v.mottakere || []).length;
    if (valgt && mottakere) return "";
    const steg = [];
    if (!valgt) steg.push(`<li><span><b>Velg høyttalere</b> og gi dem en rolle.</span><button class="knapp primar" data-action="fane" data-view="hoyttalere"><ha-icon icon="mdi:speaker-multiple"></ha-icon>Høyttalere</button></li>`);
    if (!mottakere) steg.push(`<li><span><b>Velg hvem som får push</b> på mobilen.</span><button class="knapp" data-action="fane" data-view="innstillinger"><ha-icon icon="mdi:cellphone-message"></ha-icon>Innstillinger</button></li>`);
    return `<section class="kort kom-i-gang"><header><ha-icon icon="mdi:rocket-launch-outline"></ha-icon><h2>Kom i gang</h2></header><ol>${steg.join("")}</ol></section>`;
  }

  _advarsler() {
    const linjer = [];
    const borte = this._info.missing || [];
    if (borte.length) {
      linjer.push(`<li><span><b>${borte.length === 1 ? "Én høyttaler" : `${borte.length} høyttalere`} finnes ikke lenger</b> (${esc(borte.join(", "))}). Kanskje har de fått nytt navn.</span>
        <button class="knapp primar" data-action="fane" data-view="hoyttalere">Rydd opp</button></li>`);
    }
    if (this._state("testmodus")?.state === "on") {
      const tester = [...new Set([...(this._info.values.testhoyttalere || []), this._info.values.testhoyttaler].filter(Boolean))];
      const svarer = tester.filter((id) => {
        const st = this._hass.states[id];
        return st && !["unavailable", "unknown"].includes(st.state);
      });
      if (!tester.length) {
        linjer.push(`<li><span><b>Testmodus er på, men ingen høyttalere er med i testen.</b> Slå på de du vil teste under «Høyttalere i testen».</span></li>`);
      } else if (!svarer.length) {
        linjer.push(`<li><span><b>Testmodus er på, men ingen av testhøyttalerne svarer.</b> Da spiller ingenting.</span></li>`);
      }
    } else if (this._state("varsler_pa")?.state === "off") {
      linjer.push(`<li><span><b>Høyttalervarsler er av.</b> Bare alarmer og ekstra-høyttalere spiller.</span><button class="knapp" data-action="bryter" data-key="varsler_pa">Slå på</button></li>`);
    }
    const v = this._info.values;
    const roller = new Set(["felles", "soverom", "babyrom", "gjesterom", "ekstra"].flatMap((k) => v[k] || []));
    for (const n of [1, 2, 3, 4, 5, 6]) {
      const gruppe = v[`gruppe_${n}`];
      if (!gruppe) continue;
      const st = this._hass.states[gruppe];
      const navn = esc(st?.attributes?.friendly_name || gruppe);
      const valgt = v[`gruppe_${n}_medlemmer`] || [];
      const utenfor = valgt.filter((m) => !roller.has(m)).map((m) => this._hass.states[m]?.attributes?.friendly_name || m);
      let feil = "";
      if (!st) feil = "finnes ikke";
      else if (valgt.length < 2) feil = "har ikke fått valgt høyttalerne sine (minst to), så den brukes ikke";
      else if (utenfor.length) feil = `har høyttalere som ikke er med i TTS-soner (${esc(utenfor.join(", "))}), så den brukes aldri`;
      if (feil) {
        linjer.push(`<li><span><b>Gruppe ${n} (${navn})</b> ${feil}.</span><button class="knapp" data-action="fane" data-view="innstillinger">Innstillinger</button></li>`);
      }
    }
    if (!linjer.length) return "";
    return `<section class="kort advarsel-kort"><header><ha-icon icon="mdi:alert-circle-outline"></ha-icon><h2>Sjekk dette</h2></header><ul class="advarsler">${linjer.join("")}</ul></section>`;
  }

  _oversikt() {
    return [this._advarsler(), this._komIGang(), this._alarmKort(), this._alarmlisteKort(), this._naKort(), this._hoyttalereNaKort(), this._volumKort(), this._tidKort(), this._nattkoKort(), this._sendKort()]
      .filter(Boolean)
      .join("");
  }

  _alarmKort() {
    const alarmer = this._info.alarms || [];
    if (!alarmer.length) return "";
    const rader = alarmer
      .map((a) => {
        const stille = a.stille_til && new Date(a.stille_til) > new Date() ? ` · stille til ${klokke(a.stille_til)}` : "";
        return `<li><div><b>${esc(a.push?.melding || a.tale)}</b><div class="dempet liten">Siden ${klokke(a.start)}${stille}${a.neste ? ` · gjentas ${klokke(a.neste)}` : ""}</div></div>
          <div class="knapper"><button class="knapp" data-action="stille" data-id="${esc(a.id)}"><ha-icon icon="mdi:volume-off"></ha-icon>Stille</button>
          <button class="knapp primar" data-action="kvitter" data-id="${esc(a.id)}"><ha-icon icon="mdi:check"></ha-icon>Kvitter</button></div></li>`;
      })
      .join("");
    return `<section class="kort alarm"><header><ha-icon icon="mdi:alarm-light"></ha-icon><h2>Aktiv alarm</h2></header><ul class="alarmer">${rader}</ul></section>`;
  }

  _naKort() {
    const modus = this._state("modus");
    const aktive = this._state("aktive_hoyttalere");
    const a = aktive?.attributes || {};
    const sovende = (this._info.sleeping || []).map((id) => this._hass.states[id]?.attributes?.friendly_name || id);
    const linjer = [];
    if (a.spiller_na) linjer.push(`<div><ha-icon icon="mdi:volume-high"></ha-icon>Spiller nå: «${esc(a.spiller_na)}»</div>`);
    if (a.i_ko) linjer.push(`<div><ha-icon icon="mdi:playlist-play"></ha-icon>${a.i_ko} i kø</div>`);
    if (sovende.length) linjer.push(`<div><ha-icon icon="mdi:sleep"></ha-icon>Sover: ${esc(sovende.join(", "))}</div>`);
    if (a.grunn) linjer.push(`<div class="dempet">${esc(a.grunn)}</div>`);
    const brytere = BRYTERE.map(([key, navn, ikon]) => {
      const st = this._state(key);
      const pa = st?.state === "on";
      const at = st?.attributes || {};
      let under = "";
      if (at.endres) under = `${at.endres.til ? "På" : "Av"} kl. ${klokke(at.endres.tid)}`;
      else if (at.styres_av) under = key === "baby_sover" ? `Automatisk${at.detektert ? " · i senga" : ""}` : "Følger gjestemodus";
      return `<button class="bryter ${pa ? "pa" : ""}" data-action="bryter" data-key="${key}"><ha-icon icon="${ikon}"></ha-icon><span>${navn}${under ? `<small>${esc(under)}</small>` : ""}</span><b>${pa ? "På" : "Av"}</b></button>`;
    }).join("");
    return `<section class="kort">
      <header><ha-icon icon="mdi:account-voice"></ha-icon><h2>Nå</h2><span class="mellom"></span>
        <span class="stor">${esc(modus?.state || "–")}</span></header>
      <div class="status">${linjer.join("") || `<div class="dempet">${aktive ? `${aktive.state} høyttalere får en vanlig melding nå` : ""}</div>`}</div>
      <div class="brytere">${brytere}</div>
    </section>`;
  }

  _hoyttalereNaKort() {
    const aktiveAt = this._state("aktive_hoyttalere")?.attributes || {};
    const detaljer = aktiveAt.detaljer || this._info.plan?.detaljer || [];
    if (!detaljer.length) return "";
    const viaGruppe = aktiveAt.via_gruppe && !Array.isArray(aktiveAt.via_gruppe) ? aktiveAt.via_gruppe : {};
    const test = this._state("testmodus")?.state === "on";
    const tester = new Set(this._info.values.testhoyttalere || []);
    if (this._info.values.testhoyttaler) tester.add(this._info.values.testhoyttaler);
    const rader = detaljer
      .filter((d) => !test || d.rolle !== "ekstra")
      .map((d) => {
        if (test) {
          const med = tester.has(d.entity_id);
          const status = d.spiller
            ? `<span class="ok"><ha-icon icon="mdi:check-circle"></ha-icon>${d.volum !== undefined ? `${d.volum} %` : "spiller"}</span>`
            : `<span class="dempet">${esc(med ? d.grunn : "ikke med")}</span>`;
          return `<li>
            <div class="navn" data-action="mer" data-entity="${esc(d.entity_id)}"><b>${esc(d.navn || d.entity_id)}</b><span class="merke">${esc(ROLLE_NAVN[d.rolle] || d.rolle)}</span></div>
            <div class="hoyre">${status}<label class="vippe" title="Med i testen"><input type="checkbox" data-change="med-i-test" data-entity="${esc(d.entity_id)}" ${med ? "checked" : ""}><span></span></label></div></li>`;
        }
        const bryter = this._entity(`hoyttaler_${d.entity_id}`);
        const pa = bryter ? this._hass.states[bryter]?.state === "on" : true;
        const viaG = viaGruppe[d.entity_id];
        const iTakt = viaG ? `<span class="merke" title="Spilles via ${esc(this._hass.states[viaG]?.attributes?.friendly_name || viaG)}">i takt</span>` : "";
        const ikon = !d.spiller ? regelIkon(d.grunn) : undefined;
        const blokkert = Boolean(ikon) && pa;
        const status = d.spiller
          ? `<span class="ok"><ha-icon icon="mdi:check-circle"></ha-icon>${d.volum !== undefined ? `${d.volum} %` : "spiller"}</span>`
          : ikon
            ? `<span class="chip regel"><ha-icon icon="${ikon}"></ha-icon>${esc(storForbokstav(d.grunn))}</span>`
            : `<span class="dempet">${esc(d.grunn)}</span>`;
        return `<li>
          <div class="navn" data-action="mer" data-entity="${esc(d.entity_id)}"><b>${esc(d.navn || d.entity_id)}</b><span class="merke">${esc(ROLLE_NAVN[d.rolle] || d.rolle)}</span>${iTakt}</div>
          <div class="hoyre">${status}${
            bryter ? `<label class="vippe${blokkert ? " blokkert" : ""}" title="${blokkert ? `På, men stille nå: ${esc(d.grunn)}` : "TTS på denne høyttaleren"}"><input type="checkbox" data-change="hoyttaler" data-entity="${esc(d.entity_id)}" ${pa ? "checked" : ""}><span></span></label>` : ""
          }</div></li>`;
      })
      .join("");
    const forklaring = test
      ? "Testmodus er på: bare høyttalerne du slår på her, spiller. Endringen gjelder med en gang."
      : "Hvem som får en vanlig melding akkurat nå, og hvorfor ikke. Bryteren slår TTS av for én høyttaler. Grå bryter: på, men stille nå på grunn av regelen i merket.";
    return `<section class="kort ${test ? "testkort" : ""}"><header><ha-icon icon="${test ? "mdi:test-tube" : "mdi:speaker-multiple"}"></ha-icon><h2>${test ? "Høyttalere i testen" : "Høyttalere nå"}</h2></header>
      <p class="dempet liten">${forklaring}</p>
      <ul class="liste">${rader}</ul></section>`;
  }

  _volumMaks(key) {
    const m = Number(this._info?.values?.[`maks_${key}`]);
    return Number.isFinite(m) && m >= 0 && m <= 100 ? m : 100;
  }

  _volumKort() {
    const rad = (key, navn, under = "") => {
      const st = this._state(key);
      if (!st) return "";
      const maks = this._volumMaks(key);
      const v = Math.min(this._volumHoldt[key]?.verdi ?? Math.round(Number(st.state) || 0), maks);
      return `<div class="volum"><label for="v-${key}">${navn}${under ? ` <small class="dempet">(${under})</small>` : ""}</label>
        <input id="v-${key}" type="range" min="0" max="100" step="5" value="${v}" ${this._volumApen ? "" : "disabled"} style="--v:${v}%;--maks:${maks}%${maks < 100 ? ";--strek:var(--ts-warn)" : ""}" data-change="volum" data-input="volum-vis" data-key="${key}" data-maks="${maks}"${maks < 100 ? ` title="Maks ${maks} % (Innstillinger → Volumgrenser)"` : ""}>
        <span class="verdi"><span id="vis-${key}">${v} %</span>${maks < 100 ? `<small class="maks-tekst">maks ${maks}</small>` : ""}</span></div>`;
    };
    const rader = VOLUM.map(([key, navn, under, tak]) => {
      const hoved = rad(key, navn, under);
      if (!hoved) return "";
      const sub = tak.map(([k, n]) => rad(k, n)).join("");
      return `<div class="volum-gruppe">${hoved}${sub ? `<div class="volum-tak">${sub}</div>` : ""}</div>`;
    }).join("");
    const apen = this._volumApen;
    const las = `<button class="knapp las-knapp ${apen ? "apen" : ""}" data-action="volum-las" title="${apen ? "Lås volumet" : "Lås opp for å endre volumet"}">
      <ha-icon icon="${apen ? "mdi:lock-open-variant-outline" : "mdi:lock-outline"}"></ha-icon>${apen ? "Åpen" : "Låst"}</button>`;
    return `<section class="kort ${apen ? "" : "volum-last"}"><header><ha-icon icon="mdi:volume-high"></ha-icon><h2>Volum</h2><span class="mellom"></span>${las}</header>
      <p class="dempet liten">${apen ? "Låses igjen av seg selv etter ett minutt uten endringer." : "Trykk på hengelåsen for å endre."} Innrykket er tak for raden over: om natta og når babyen sover spilles det høyst så høyt. Ekstra påvirkes ikke. Grenser for sliderne settes under Innstillinger → Volumgrenser.</p>${rader}</section>`;
  }

  _tidKort() {
    const tid = (key) => String(this._state(key)?.state || "").slice(0, 5);
    const minutt = (hhmm) => {
      const [h, m] = hhmm.split(":").map(Number);
      return Number.isFinite(h) ? h * 60 + (m || 0) : null;
    };
    const na = new Date();
    const naMin = na.getHours() * 60 + na.getMinutes();
    const innenfor = (fra, til) => {
      const f = minutt(fra), t = minutt(til);
      if (f === null || t === null || f === t) return true;
      return f < t ? naMin >= f && naMin < t : naMin >= f || naMin < t;
    };
    // Grønne biter av døgnet (i prosent), takler tidsrom over midnatt.
    const biter = (fra, til) => {
      const f = minutt(fra), t = minutt(til);
      if (f === null || t === null || f === t) return [[0, 100]];
      const p = (x) => (x / 1440) * 100;
      return f < t ? [[p(f), p(t)]] : [[p(f), 100], [0, p(t)]];
    };
    const linje = (gronn, sperret, merke) => {
      const deler = gronn
        .map(([a, b]) => `<span class="del ${merke}" style="left:${a}%;width:${b - a}%"></span>`)
        .join("");
      return `<div class="dognlinje ${sperret ? "sperret" : ""}">${deler}
        <span class="na" style="left:${(naMin / 1440) * 100}%"></span></div>`;
    };
    const felt = (key) =>
      this._state(key) ? `<input type="time" value="${esc(tid(key))}" data-change="tid" data-key="${key}">` : "–";
    const pa = (key) => this._state(key)?.state === "on";

    const dagFra = tid("dag_fra"), dagTil = tid("dag_til");
    const babyFra = tid("baby_fra"), babyTil = tid("baby_til");
    const kilde = this._info.values.dagtid_kilde || "tid";
    const harSovn = (this._info.values.sovn_sensorer || []).length > 0;
    const brukSovn = harSovn && kilde !== "tid";
    const dagSensor = this._state("dagtid");
    const dag = dagSensor ? dagSensor.state === "on" : innenfor(dagFra, dagTil);
    const sovende = (this._info.sleeping || []).map((id) => this._entitetNavn(id));
    const sovTekst = sovende.length ? `Sover nå: ${sovende.join(", ")}` : "Ingen sover nå";
    // Hvordan dagtid bestemmes, i klartekst under felles.
    const dagRegel =
      kilde === "sovn" && harSovn
        ? `<div class="regel-tid">Dagtid: når ingen sover (søvnsensorer). ${esc(sovTekst)}.</div>`
        : `<div class="regel-tid">Dagtid fra ${felt("dag_fra")} til ${felt("dag_til")}${
            brukSovn ? `<span>og ingen sover</span>` : ""
          }</div>${brukSovn ? `<div class="regel-tekst">${esc(sovTekst)}.</div>` : ""}`;

    const rader = [];
    // Natteregler: info og advarsel per rom (alarm går alltid ut).
    const vals = this._info.values || {};
    const STD = { felles: ["spill", "spill"], soverom: ["stille", "spill"], babyrom: ["stille", "stille"], gjesterom: ["spill", "spill"] };
    const nattRegel = (rom) => {
      const [i, a] = ["info", "advarsel"].map((p, n) => (vals[`natt_${rom}_${p}`] || STD[rom][n]) === "spill");
      const deler = [];
      if (i) deler.push("info");
      if (a) deler.push("advarsler");
      return `Om natta: ${deler.length ? deler.join(" og ") + " med nattvolum" : "bare alarm"}.`;
    };
    const delvis = vals.leggemodus === "delvis";

    // Fellesareal: alltid, men med nattvolum utenfor dagtid.
    rader.push(`<div class="regel">
      <div class="regel-topp"><b>Fellesareal</b><span class="status ok">Spiller${dag ? "" : " med nattvolum"}</span></div>
      ${linje([[0, 100]], false, "natt")}
      ${kilde === "sovn" && harSovn ? "" : `<div class="dagdel">${linje(biter(dagFra, dagTil), false, "")}</div>`}
      ${dagRegel}
      <div class="regel-tekst">Lysere grønt er natt: da er volumet høyst «Om natta, maks». ${nattRegel("felles")} ${delvis ? "Delvis leggetid: spiller til alle søvnsensorene sover." : ""} Velg hva som bestemmer dagtid under Innstillinger → Automatikk.</div>
    </div>`);

    // Soverom: natt også når noen sover.
    const noenSover = sovende.length > 0;
    rader.push(`<div class="regel">
      <div class="regel-topp"><b>Soverom</b><span class="status ${dag && !noenSover ? "ok" : "av"}">${dag && !noenSover ? "Spiller" : "Natt"}</span></div>
      ${linje([[0, 100]], false, "natt")}
      ${kilde === "sovn" && harSovn ? "" : `<div class="dagdel">${linje(biter(dagFra, dagTil), noenSover, "")}</div>`}
      <div class="regel-tekst">Natt utenfor dagtid og når noen sover, også på dagtid${noenSover ? " (sover nå)" : ""}. ${nattRegel("soverom")}</div>
    </div>`);

    // Barnerom.
    const babytid = innenfor(babyFra, babyTil);
    const babySover = pa("baby_sover");
    const babyGrunn = babySover ? "Stille: baby sover" : !babytid ? "Stille: utenfor babytid" : "Spiller";
    rader.push(`<div class="regel">
      <div class="regel-topp"><b>Barnerom</b><span class="status ${babySover || !babytid ? "av" : "ok"}">${babyGrunn}</span></div>
      ${linje(biter(babyFra, babyTil), babySover, "")}
      <div class="regel-tid">Kan spille fra ${felt("baby_fra")} til ${felt("baby_til")}</div>
      <div class="regel-tekst">Aldri mens <b>Baby sover</b> er på${babySover ? " (på nå)" : ""}. Utenfor babytid: ${nattRegel("babyrom").replace("Om natta: ", "")}</div>
    </div>`);

    // Gjesterom.
    const gjester = pa("gjester");
    const soverHer = pa("sover_gjesterom");
    const gjestStille = gjester || (soverHer && (!dag || noenSover));
    const gjestGrunn = gjester ? "Stille: gjester" : gjestStille ? "Stille: dere sover her" : `Spiller${dag ? "" : " med nattvolum"}`;
    rader.push(`<div class="regel">
      <div class="regel-topp"><b>Gjesterom</b><span class="status ${gjestStille ? "av" : "ok"}">${gjestGrunn}</span></div>
      ${linje([[0, 100]], gjester || soverHer, "natt")}
      ${kilde === "sovn" && harSovn ? "" : `<div class="dagdel">${linje(biter(dagFra, dagTil), gjester, "")}</div>`}
      <div class="regel-tekst">Som Fellesareal, med samme volum. Aldri mens <b>Overnattingsgjester</b> er på${gjester ? " (på nå)" : ""}. ${nattRegel("gjesterom")} Når <b>Sover på gjesterommet</b> er på${soverHer ? " (på nå)" : ""}, følger det soverommets regler.</div>
    </div>`);

    rader.push(`<div class="regel">
      <div class="regel-topp"><b>Nattkø</b></div>
      <div class="regel-tid">Spilles når ingen sover lenger, eller senest ${felt("nattko_senest")}</div>
    </div>`);

    const skala = `<div class="skala"><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></div>`;
    return `<section class="kort"><header><ha-icon icon="mdi:clock-outline"></ha-icon><h2>Når spiller hvert rom?</h2></header>
      <p class="dempet liten">Grønt = kan spille. Den loddrette streken er klokka nå. Ekstra-høyttalere (f.eks. verkstedet) får alle meldinger døgnet rundt.</p>
      ${skala}${rader.join("")}</section>`;
  }

  _nattkoKort() {
    const ko = this._info.night_queue || [];
    const rader = ko
      .map((k) => {
        const p = PRIO[k.prioritet] || PRIO.info;
        return `<li><div><span class="prikk ${p.klasse}"></span><b>${esc(k.melding)}</b><div class="dempet liten">${dato(k.tid)} · ${p.navn}</div></div>
          <button class="ikon-knapp" data-action="slett-nattko" data-uid="${esc(k.uid)}" title="Slett"><ha-icon icon="mdi:delete-outline"></ha-icon></button></li>`;
      })
      .join("");
    return `<section class="kort"><header><ha-icon icon="mdi:playlist-clock"></ha-icon><h2>Nattkø</h2><span class="mellom"></span>
        <button class="knapp" data-action="knapp" data-key="gjenta_siste"><ha-icon icon="mdi:replay"></ha-icon>Gjenta siste</button>
        ${ko.length ? `<button class="knapp" data-action="knapp" data-key="spill_nattko"><ha-icon icon="mdi:play"></ha-icon>Spill nå</button>` : ""}</header>
      ${ko.length ? `<ul class="liste">${rader}</ul>` : `<p class="dempet">Tom. Meldinger som kommer mens noen sover, venter her.</p>`}</section>`;
  }

  _sendKort() {
    const s = this._send;
    const prio = Object.entries(PRIO)
      .map(([k, p]) => `<option value="${k}" ${s.prioritet === k ? "selected" : ""}>${p.navn}</option>`)
      .join("");
    return `<section class="kort"><header><ha-icon icon="mdi:send-outline"></ha-icon><h2>Send varsel</h2></header>
      <textarea id="send-melding" rows="2" placeholder="Skriv en melding …" data-input="send" data-key="melding">${esc(s.melding)}</textarea>
      <div class="send-rad">
        <select data-change="send" data-key="prioritet">${prio}</select>
        <label class="hake"><input type="checkbox" data-change="send" data-key="tts" ${s.tts ? "checked" : ""}>Høyttalere</label>
        <label class="hake"><input type="checkbox" data-change="send" data-key="push" ${s.push ? "checked" : ""}>Push</label>
        <label class="hake"><input type="checkbox" data-change="send" data-key="kvittering" ${s.kvittering ? "checked" : ""}>Må kvitteres</label>
        <span class="mellom"></span>
        <button class="knapp primar" data-action="send"><ha-icon icon="mdi:send"></ha-icon>Send</button>
      </div>
      <p class="dempet liten">Tips: slå på Testmodus først, så spiller bare testhøyttaleren.</p></section>`;
  }

  // ------------------------------------------------------------ fane: høyttalere

  _hoyttalerFane() {
    const r = this._roller || this._rollerFraInfo();
    this._roller = r;
    const sok = this._sok.trim().toLowerCase();
    let liste = this._info.speakers || [];
    if (sok) liste = liste.filter((h) => `${h.navn} ${h.omrade || ""} ${h.entity_id}`.toLowerCase().includes(sok));
    if (this._bareValgte) liste = liste.filter((h) => r.roller[h.entity_id] || r.tester.has(h.entity_id) || r.alarm.has(h.entity_id));
    const alarmValgte = this._info.values.alarm_modus === "valgte";
    const infoVolum = this._info.values.info_volum || {};

    let forrige = null;
    const rader = liste
      .map((h) => {
        const omrade = h.borte ? "Finnes ikke lenger – ta dem ut" : h.omrade || "Uten område";
        const overskrift = omrade !== forrige ? `<li class="omrade ${h.borte ? "advarsel" : ""}">${esc(omrade)}</li>` : "";
        forrige = omrade;
        if (h.borte) {
          const bruk = [ROLLER.find(([v]) => v === r.roller[h.entity_id])?.[1], r.tester.has(h.entity_id) ? "Test" : "", r.alarm.has(h.entity_id) ? "Alarm" : ""]
            .filter(Boolean).join(", ");
          return `${overskrift}<li class="borte-rad">
            <div class="navn"><b>${esc(h.navn)}</b><div class="dempet liten">${esc(h.entity_id)} · brukt som ${esc(bruk || "–")}</div></div>
            <div class="hoyre"><button class="knapp" data-action="fjern-hoyttaler" data-entity="${esc(h.entity_id)}"><ha-icon icon="mdi:delete-outline"></ha-icon>Ta ut</button></div></li>`;
        }
        const rolle = r.roller[h.entity_id] || "";
        const valg = ROLLER.map(([v, n]) => `<option value="${v}" ${v === rolle ? "selected" : ""}>${n}</option>`).join("");
        const borte = ["unavailable", "unknown"].includes(h.tilstand);
        return `${overskrift}<li class="${borte ? "borte" : ""} ${rolle ? "valgt" : ""}">
          <div class="navn"><b>${esc(h.navn)}</b><div class="dempet liten">${esc(h.entity_id)}${h.plattform ? ` · ${esc(h.plattform)}` : ""}${borte ? " · utilgjengelig" : ""}</div></div>
          <div class="hoyre rolle-valg">
            <select data-change="rolle" data-entity="${esc(h.entity_id)}">${valg}</select>
            <label class="hake" title="Spiller når Testmodus er på"><input type="checkbox" data-change="test-hoyttaler" data-entity="${esc(h.entity_id)}" ${r.tester.has(h.entity_id) ? "checked" : ""}>Test</label>
            <label class="hake ${alarmValgte ? "" : "dempet"}" title="Brukes når alarm er satt til «Bare valgte»"><input type="checkbox" data-change="alarm-hoyttaler" data-entity="${esc(h.entity_id)}" ${r.alarm.has(h.entity_id) ? "checked" : ""}>Alarm</label>
            ${rolle ? `<label class="hake info-volum" title="Volum for info-meldinger på denne høyttaleren. Tomt = rollens volum. Natt- og babygrensen gjelder fortsatt."><span>Info</span><input type="number" min="0" max="100" step="5" inputmode="numeric" placeholder="${esc(String(this._rollevolum(rolle) ?? ""))}" data-change="info-volum" data-entity="${esc(h.entity_id)}" value="${infoVolum[h.entity_id] ?? ""}">%</label>` : ""}
          </div></li>`;
      })
      .join("");

    const telle = (rolle) => Object.values(r.roller).filter((x) => x === rolle).length;
    const sammendrag = ROLLER.slice(1).map(([v, n]) => `<span class="chip">${n}: ${telle(v)}</span>`).join("");
    const lagreLinje = this._rollerEndret
      ? `<div class="lagre-linje"><span>Du har endringer som ikke er lagret.</span><span class="mellom"></span>
          <button class="knapp" data-action="angre-roller">Angre</button>
          <button class="knapp primar" data-action="lagre-roller" ${this._lagrer ? "disabled" : ""}>Lagre</button></div>`
      : "";
    return `<section class="kort">
      <header><ha-icon icon="mdi:speaker-multiple"></ha-icon><h2>Høyttalere og roller</h2></header>
      <dl class="forklaring">
        <dt>Fellesareal</dt><dd>Stue, kjøkken, gang og bad. Spiller alltid, om natta med nattvolum etter natteregler.</dd>
        <dt>Soverom</dt><dd>Der dere sover. Natt når noen sover, også på dagtid. Om natta etter natteregler (standard: bare advarsler og alarm).</dd>
        <dt>Barnerom</dt><dd>Spiller bare mellom «Babyrom fra» og «til», og aldri mens «Baby sover» er på.</dd>
        <dt>Gjesterom</dt><dd>Som fellesareal, men aldri mens «Overnattingsgjester» er på. Med «Sover på gjesterommet» følger det soverommets regler.</dd>
        <dt>Ekstra</dt><dd>Får alle meldinger med en gang, uansett tid og søvn (f.eks. verkstedet).</dd>
        <dt>Test</dt><dd>Spiller når Testmodus er på (du kan velge flere). Kan også velges rett på Oversikt mens Testmodus er på.</dd>
        <dt>Alarm</dt><dd>Brukes når alarm er satt til «Bare valgte» under Innstillinger.</dd>
      </dl>
      <p class="dempet liten">Test og Alarm lagres med en gang. Bytter du rolle, må du trykke Lagre, og da lastes integrasjonen på nytt fordi hver høyttaler får sin egen bryter.</p>
      <div class="chips">${sammendrag}</div>
      <div class="sok-rad"><input type="search" placeholder="Søk etter høyttaler eller rom …" value="${esc(this._sok)}" data-input="sok-hoyttaler">
        <label class="hake"><input type="checkbox" data-change="bare-valgte" ${this._bareValgte ? "checked" : ""}>Bare valgte</label></div>
      <ul class="liste hoyttalere">${rader || `<li class="dempet">Ingen treff.</li>`}</ul>
    </section>${lagreLinje}`;
  }

  // ------------------------------------------------------------ fane: statistikk

  _statistikkFane() {
    const st = this._stat;
    const valg = [[1, "I dag"], [7, "7 dager"], [30, "30 dager"], [90, "90 dager"]]
      .map(([n, tekst]) => `<button class="chip knapp-chip ${st.dager === n ? "pa" : ""}" data-action="stat-dager" data-dager="${n}">${tekst}</button>`)
      .join("");
    const prioValg = PRIO_REKKE
      .map((p) => `<button class="chip knapp-chip ${PRIO[p].klasse} ${st.prio.has(p) ? "pa" : ""}" data-action="stat-prio" data-prio="${p}">${PRIO[p].navn}</button>`)
      .join("");
    const topp = `<div class="stat-topp"><div class="chips">${valg}</div><div class="chips">${prioValg}</div><span class="mellom"></span>
      <button class="ikon-knapp" data-action="stat-dager" data-dager="${st.dager}" title="Oppdater"><ha-icon icon="mdi:refresh"></ha-icon></button></div>`;
    if (st.feil) return topp + `<div class="kort feil">${esc(st.feil)}</div>`;
    const s = st.data;
    if (!s) return topp + `<div class="laster">Laster …</div>`;

    const sek = (v) => (v == null ? "–" : `${String(v.toFixed(1)).replace(".", ",")} s`);
    const reserveSum = s.reserve.feil + s.reserve.treg + s.reserve.haster;
    const brikke = (tittel, verdi, under, klasse = "") =>
      `<div class="stat-brikke ${klasse}"><div class="dempet liten">${tittel}</div><div class="stat-tall">${verdi}</div><div class="dempet liten">${under}</div></div>`;
    const problemer = s.ikke_startet + s.feilet;
    const brikker = `<div class="stat-brikker">
      ${brikke("Meldinger spilt", s.antall, `${s.varsler} varsler sendt`)}
      ${brikke("Tid til lyd", sek(s.totalt.median), `typisk · 9 av 10: ${sek(s.totalt.p90)}`)}
      ${brikke("Lage talen", sek(s.generering.median), `typisk · lengste ${sek(s.generering.maks)}`)}
      ${brikke("Startet ikke", problemer, problemer ? `${s.ikke_startet} uten lyd · ${s.feilet} feilet` : "alle spilte", problemer ? "advar" : "")}
      ${brikke("Reservestemme", reserveSum, reserveSum || s.reserve.reserve_feilet ? `${s.reserve.haster} valgt · ${s.reserve.feil} feil · ${s.reserve.treg} treg${s.reserve.reserve_feilet ? ` · ${s.reserve.reserve_feilet} feilet selv` : ""}` : "ikke brukt", s.reserve.reserve_feilet ? "advar" : "")}
    </div>`;

    if (!s.antall && !s.varsler) {
      return topp + brikker + `<section class="kort"><p>Ingen målinger i perioden ennå. Hver melding som spilles fra nå av blir målt: hvor lang tid talen tar å lage, og når hver høyttaler begynner å spille.</p></section>`;
    }

    const prioFarger = [["info", "Info", "var(--ts-info)"], ["advarsel", "Advarsel", "var(--ts-warn)"], ["alarm", "Alarm", "var(--ts-bad)"]];
    const forklaring = `<div class="stat-forklaring">${prioFarger
      .map(([, navn, farge]) => `<span><i style="background:${farge}"></i>${navn}</span>`).join("")}</div>`;

    // Søyler per dag, stablet etter prioritet (HTML, så teksten ikke skaleres).
    const dager = s.per_dag;
    const maksDag = Math.max(1, ...dager.map((d) => d.info + d.advarsel + d.alarm));
    const hvert = dager.length > 14 ? Math.ceil(dager.length / 7) : 1;
    const dagKolonner = dager
      .map((d, i) => {
        const sum = d.info + d.advarsel + d.alarm;
        const dato = new Date(`${d.dato}T12:00:00`);
        const tips = `${dato.toLocaleDateString("nb-NO", { weekday: "short", day: "numeric", month: "short" })}: ${sum} spilt (info ${d.info}, advarsel ${d.advarsel}, alarm ${d.alarm}) · ${d.varsler} varsler, ${d.push} med push`;
        const deler = prioFarger
          .filter(([k]) => d[k] > 0)
          .map(([k, , farge]) => `<span style="height:${(d[k] / maksDag) * 100}%;background:${farge}"></span>`)
          .reverse()
          .join("");
        const etikett = i % hvert === 0 || i === dager.length - 1
          ? dato.toLocaleDateString("nb-NO", { day: "numeric", month: "numeric" }) : "";
        return `<div class="kol" title="${esc(tips)}"><div class="stabel">${deler}</div><div class="kol-etikett">${etikett}</div></div>`;
      })
      .join("");
    const dagKort = `<section class="kort"><header><ha-icon icon="mdi:calendar-blank-outline"></ha-icon><h2>Meldinger per dag</h2></header>
      ${forklaring}<div class="kolonner" role="img" aria-label="Meldinger spilt per dag"><div class="y-maks">${maksDag}</div>${dagKolonner}</div></section>`;

    // Når på døgnet.
    const timer = s.per_time;
    const maksT = Math.max(1, ...timer);
    const timeKolonner = timer
      .map((n, t) => `<div class="kol" title="kl. ${String(t).padStart(2, "0")}–${String((t + 1) % 24).padStart(2, "0")}: ${n} meldinger"><div class="stabel">${n ? `<span style="height:${(n / maksT) * 100}%;background:var(--primary-color)"></span>` : ""}</div><div class="kol-etikett">${t % 3 === 0 ? String(t).padStart(2, "0") : ""}</div></div>`)
      .join("");
    const timeKort = `<section class="kort"><header><ha-icon icon="mdi:clock-outline"></ha-icon><h2>Når på døgnet</h2></header>
      <div class="kolonner lav" role="img" aria-label="Meldinger per time"><div class="y-maks">${maksT}</div>${timeKolonner}</div></section>`;

    // Høyttalere: tid fra Chime TTS fikk beskjed til høyttaleren startet.
    const maksMed = Math.max(0.1, ...s.hoyttalere.map((h) => h.p90 || h.median || 0));
    const hRader = s.hoyttalere
      .map((h) => {
        const andel = h.median != null ? Math.max(2, (h.median / maksMed) * 100) : 0;
        const p90 = h.p90 != null ? Math.min(100, (h.p90 / maksMed) * 100) : 0;
        return `<tr>
          <td><b>${esc(h.navn)}</b><div class="dempet liten">${esc(h.entity_id)}</div></td>
          <td class="tall-kol">${h.antall}</td>
          <td class="stolpe-kol"><div class="stolpe" title="typisk ${sek(h.median)}, 9 av 10 under ${sek(h.p90)}"><span class="p90" style="width:${p90}%"></span><span class="med" style="width:${andel}%"></span></div></td>
          <td class="tall-kol">${sek(h.median)}</td>
          <td class="tall-kol">${sek(h.p90)}</td>
          <td class="tall-kol">${sek(h.maks)}</td>
          <td class="tall-kol ${h.ikke_startet ? "advar-tekst" : "dempet"}">${h.ikke_startet ? `<ha-icon icon="mdi:alert-outline"></ha-icon>${h.ikke_startet}` : "0"}</td>
        </tr>`;
      })
      .join("");
    const hKort = `<section class="kort"><header><ha-icon icon="mdi:speaker-multiple"></ha-icon><h2>Høyttalere</h2></header>
      <p class="dempet liten">Tid fra meldingen er klar til høyttaleren begynner å spille. Mørk del er typisk tid, lys del er 9 av 10.</p>
      <div class="tabell-rull"><table class="stat-tabell"><thead><tr><th>Høyttaler</th><th class="tall-kol">Spilt</th><th></th><th class="tall-kol">Typisk</th><th class="tall-kol">9 av 10</th><th class="tall-kol">Lengste</th><th class="tall-kol">Startet ikke</th></tr></thead>
      <tbody>${hRader || `<tr><td colspan="7" class="dempet">Ingen målinger ennå.</td></tr>`}</tbody></table></div></section>`;

    // Stemmer.
    const mRader = s.motorer
      .map((m) => `<tr><td><b>${esc(motorNavn(m.motor))}</b><div class="dempet liten">${esc(m.motor)}</div></td>
        <td class="tall-kol">${m.antall}</td><td class="tall-kol">${sek(m.median)}</td><td class="tall-kol">${sek(m.p90)}</td><td class="tall-kol">${sek(m.maks)}</td>
        <td class="tall-kol ${m.feil ? "advar-tekst" : "dempet"}">${m.feil}</td></tr>`)
      .join("");
    const mKort = `<section class="kort"><header><ha-icon icon="mdi:account-voice"></ha-icon><h2>Stemmer</h2></header>
      <p class="dempet liten">Hvor lang tid det tar å lage talen. Gjentatte meldinger går raskt fordi lyden ligger i hurtigminnet. «Feil» teller ganger stemmen feilet eller var for treg, så reserven tok over.</p>
      <div class="tabell-rull"><table class="stat-tabell"><thead><tr><th>Stemme</th><th class="tall-kol">Brukt</th><th class="tall-kol">Typisk</th><th class="tall-kol">9 av 10</th><th class="tall-kol">Lengste</th><th class="tall-kol">Feil</th></tr></thead>
      <tbody>${mRader || `<tr><td colspan="6" class="dempet">Ingen målinger ennå.</td></tr>`}</tbody></table></div></section>`;

    // Siste avspillinger.
    const RESERVE = { feil: "reserve fordi hovedstemmen feilet", treg: "reserve fordi hovedstemmen var treg", haster: "valgt for prioriteten" };
    const alleSiste = s.siste;
    const siste = (st.alle ? alleSiste : alleSiste.slice(0, 8))
      .map((r) => {
        const tid = new Date(r.tid).toLocaleString("nb-NO", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
        const p = PRIO[r.prioritet] || PRIO.info;
        const hoyt = Object.entries(r.hoyttalere || {})
          .map(([e, v]) => `<span class="chip liten-chip ${v == null ? "advar" : ""}">${esc(r.navn?.[e] || e)} ${v == null ? "startet ikke" : sek(v)}</span>`)
          .join("");
        return `<li class="siste-rad"><div class="navn">
          <div><span class="chip ${p.klasse}">${p.navn}</span> <b>${esc(r.melding || "")}</b></div>
          ${r.jul ? `<div class="liten">🎄 ${esc(r.jul)}</div>` : ""}
          <div class="dempet liten">${tid} · ${esc(motorNavn(r.motor))}${r.jul_s != null ? ` · julemodus ${sek(r.jul_s)}` : ""}${r.jul_feil ? ` · julemodus feilet: ${esc(r.jul_feil)}` : ""}${r.reserve ? ` · ${RESERVE[r.reserve]}` : ""}${r.reserve_feil ? ` · reservestemmen feilet: ${esc(r.reserve_feil)}` : ""}${r.hoved_feil && !r.reserve ? ` · ${esc(r.hoved_feil)}` : ""} · kø ${sek(r.ko_s)} · tale ${sek(r.generering_s)} · til lyd ${sek(r.totalt_s)}${r.chime_feil ? ` · feil: ${esc(r.chime_feil)}` : ""}</div>
          <div class="chips">${hoyt}</div></div></li>`;
      })
      .join("");
    const sisteKort = `<section class="kort"><header><ha-icon icon="mdi:format-list-bulleted"></ha-icon><h2>Siste avspillinger</h2></header>
      <ul class="liste">${siste || `<li class="dempet">Ingen ennå.</li>`}</ul>
      ${alleSiste.length > 8 ? `<button class="knapp" data-action="stat-alle">${st.alle ? "Vis færre" : `Vis ${alleSiste.length - 8} til`}</button>` : ""}</section>`;

    const fra = s.forste_maling ? new Date(s.forste_maling).toLocaleDateString("nb-NO", { day: "numeric", month: "long" }) : null;
    const nullstill = `<p class="dempet liten midt">${fra ? `Målt siden ${fra}. ` : ""}Antall varsler kommer fra loggen.
      <button class="knapp liten-knapp-tekst" data-action="stat-nullstill">${st.bekreft ? "Trykk igjen for å nullstille" : "Nullstill målingene"}</button></p>`;
    const pRader = (s.per_prioritet_tall || [])
      .map((r) => `<tr class="${st.prio.has(r.prioritet) ? "" : "dempet"}">
        <td><span class="chip ${PRIO[r.prioritet].klasse}">${PRIO[r.prioritet].navn}</span></td>
        <td class="tall-kol">${r.antall}</td>
        <td class="tall-kol">${sek(r.totalt.median)}</td>
        <td class="tall-kol">${sek(r.generering.median)}</td>
        <td>${r.motorer.map(([m, n]) => `<span class="chip liten-chip">${esc(motorNavn(m))} ${n}</span>`).join(" ") || "–"}</td>
        <td class="tall-kol">${r.reserve}</td></tr>`)
      .join("");
    const pKort = `<section class="kort"><header><ha-icon icon="mdi:compare-horizontal"></ha-icon><h2>Info, advarsel og alarm</h2></header>
      <p class="dempet liten">Sammenlign prioritetene, f.eks. om alarm med egen stemme kommer raskere ut. Gjelder alltid alle tre, uansett filter.</p>
      <div class="tabell-rull"><table class="stat-tabell"><thead><tr><th></th><th class="tall-kol">Spilt</th><th class="tall-kol">Tid til lyd</th><th class="tall-kol">Lage talen</th><th>Stemme</th><th class="tall-kol">Reserve</th></tr></thead>
      <tbody>${pRader}</tbody></table></div></section>`;
    return topp + brikker + pKort + (st.dager > 1 ? dagKort : "") + timeKort + hKort + mKort + sisteKort + nullstill;
  }

  // ------------------------------------------------------------ fane: info

  _infoEnhetsvakt(kode) {
    const sensor = this._entity("enhetsvakt") || "sensor.tts_soner_enhetsvakt";
    return `
      <p>Enhetsvakten passer på at utstyret virker, uten lister du må holde ved like. Den finner selv:</p>
      <ul>
        <li><b>Sikkerhetsutstyr</b> som mister kontakten: røykvarslere, gass, CO, vannlekkasje og låser.</li>
        <li><b>Problem-sensorer</b> som slår inn, f.eks. papirstopp eller feil på støvsugeren.</li>
        <li><b>Tjenester</b> i Uptime Kuma som er nede.</li>
        <li><b>Frakoblet utstyr</b>: enheter der alt er utilgjengelig. Én død sensor på en enhet som ellers virker, regnes ikke.</li>
      </ul>
      <p>Hver type kan varsles straks, tas med i den daglige samlemeldingen eller slås av (Innstillinger → Enhetsvakt). Varslene er push til mottakerne du velger, aldri til alle. Når feilen er rettet, fjernes varselet fra telefonene. Er det mer enn 3 nye feil av samme type på én gang, kommer de i ett varsel.</p>
      <p><b>Ignorer</b> på fanen Enhetsvakt kan gjelde bare sensorene, hele enheten, hele rommet eller hele integrasjonen. «Ignorer» i et push-varsel gjelder sensorene i varselet.</p>
      <h3>Sensoren</h3>
      <p><code>${esc(sensor)}</code> viser antall enheter med feil. Attributtene har antallet og lista per type, f.eks. til et kort eller en automasjon:</p>
      ${kode(`{{ state_attr('${sensor}', 'antall').sikkerhet }}`)}
      <h3>Handlinger</h3>
      ${kode(`action: tts_soner.enhetsvakt_samlemelding
data:
  alle: true  # også det som er meldt før`)}
      ${kode(`action: tts_soner.enhetsvakt_ignorer
data:
  area_id: hage  # eller entity_id, device_id, integrasjon`)}`;
  }

  _infoFane() {
    const v = this._info.values;
    const ent = (n, reserve) => this._entity(n) || reserve;
    const mottaker = (v.mottakere || [])[0] || "mobile_app_telefon";
    const dagtid = ent("dagtid", "binary_sensor.tts_soner_dagtid");
    const babySover = ent("baby_sover", "switch.tts_soner_baby_sover");
    const aktivAlarm = ent("aktiv_alarm", "binary_sensor.tts_soner_aktiv_alarm");
    this._eksempler = [];
    const kode = (tekst) => {
      const nr = this._eksempler.push(tekst.trim()) - 1;
      return `<div class="kode"><button class="ikon-knapp kopier" data-action="kopier" data-nr="${nr}" title="Kopier"><ha-icon icon="mdi:content-copy"></ha-icon></button><pre>${esc(tekst.trim())}</pre></div>`;
    };
    const del = (id, ikon, tittel, innhold) => {
      const apen = this._infoApen.has(id);
      return `<section class="kort info-del ${apen ? "apen" : ""}">
        <button class="info-topp" data-action="info-del" data-del="${id}"><ha-icon icon="${ikon}"></ha-icon><h2>${tittel}</h2><span class="mellom"></span><ha-icon class="pil" icon="${apen ? "mdi:chevron-up" : "mdi:chevron-down"}"></ha-icon></button>
        ${apen ? `<div class="info-innhold">${innhold}</div>` : ""}</section>`;
    };

    const slik = `
      <ol class="trinn">
        <li><b>En automasjon sender et varsel</b> med <code>tts_soner.varsle</code> (push og/eller høyttalere) eller <code>tts_soner.say</code> (bare høyttalere).</li>
        <li><b>Prioriteten</b> (info, advarsel eller alarm) bestemmer lyd og nivå på mobilen, og om høyttalerne spiller.</li>
        <li><b>Reglene</b> bestemmer hvilke høyttalere som spiller og hvor høyt: rolle, klokkeslett, dagtid, Baby sover, Overnattingsgjester og søvn. Kortet «Hvem får en melding nå?» på Oversikt viser resultatet akkurat nå.</li>
        <li><b>Sover noen</b>, legges info og advarsler i <b>nattkøen</b> og spilles når dere står opp (eller senest ved «Nattkø senest»). Alarmer spilles alltid med en gang.</li>
        <li><b>Talen lages</b> av hovedstemmen. Feiler den eller er treg, eller meldingen haster, tar reservestemmen over (velges under Innstillinger → Lyd og stemme).</li>
        <li><b>Meldingene står i kø</b> og spilles én etter én, så de ikke snakker i munnen på hverandre. Alt havner i loggen under Varsler, og tidene i Statistikk.</li>
      </ol>
      <p class="dempet liten">Du trenger ikke kjenne til høyttalerne i automasjonene. Bytter du høyttaler eller rolle her, gjelder det alle automasjoner med en gang.</p>`;

    const prio = `
      <table class="info-tabell">
        <thead><tr><th></th><th>Mobil</th><th>Høyttalere</th><th>Om natta</th></tr></thead>
        <tbody>
          <tr><td><span class="chip info">Info</span></td><td>Vanlig varsel</td><td>Bare med <code>varsle_tts: true</code></td><td>Nattkø</td></tr>
          <tr><td><span class="chip warn">Advarsel</span></td><td>Høy prioritet, bryter gjennom «Fokus» på iPhone</td><td>${v.advarsel_spill === "med_varsle_tts" ? "Bare med <code>varsle_tts: true</code>" : "Alltid"}</td><td>Nattkø</td></tr>
          <tr><td><span class="chip bad">Alarm</span></td><td>Alarmlyd, også på lydløs. Kan kreve kvittering</td><td>${v.alarm_spill === "med_varsle_tts" ? "Bare med <code>varsle_tts: true</code>" : "Alltid"} (alarmvolum)</td><td>Spilles med en gang</td></tr>
        </tbody>
      </table>
      <p class="dempet liten"><code>ignorer_sovn: true</code> hopper over nattkøen for én melding. Ekstra-høyttalerne får alt med en gang uansett.</p>`;

    const handlinger = `
      <dl class="forklaring">
        <dt><code>tts_soner.say</code></dt><dd>Bare høyttalere. Raskest å skrive. <code>vent: true</code> får automasjonen til å vente til meldingen er spilt.</dd>
        <dt><code>tts_soner.varsle</code></dt><dd>Alt i ett: push med bilde og knapper, høyttalere, alarm og logg. I automasjonsredigeringen ligger push- og kvitteringsfeltene i egne grupper, så et vanlig info-varsel bare trenger melding og prioritet.</dd>
        <dt><code>tts_soner.kvitter</code></dt><dd>Kvitterer en alarm (<code>alarm_id</code>), eller alle hvis tom. Gjelder også alarmlista.</dd>
        <dt><code>tts_soner.normal</code></dt><dd>Feilen bak en <code>alarm_id</code> i alarmlista er borte: raden blir lyseblå til den kvitteres.</dd>
        <dt><code>tts_soner.stille</code></dt><dd>Stopper lyden på høyttalerne en stund. Alarmen må fortsatt kvitteres.</dd>
        <dt><code>tts_soner.hent_logg</code></dt><dd>Henter loggen til en variabel, med filter og søk.</dd>
      </dl>
      <h3>Bare høyttalere</h3>
      ${kode(`
action: tts_soner.say
data:
  message: "Vaskemaskinen er ferdig"`)}
      <h3>Push og høyttalere</h3>
      ${kode(`
action: tts_soner.varsle
data:
  message: "Ytterdøra har stått åpen i 10 minutter"
  prioritet: advarsel
  tts_melding: "Ytterdøra er åpen"   # valgfritt: kortere tekst for høyttalerne
  mottakere:                         # valgfritt: tomt = alle i oppsettet
    - ${mottaker}
  bilde: camera.inngang              # valgfritt: kamerabilde i varselet
  tag: ytterdor                      # ny push med samme tag erstatter den gamle`)}
      <h3>Hente loggen</h3>
      ${kode(`
action: tts_soner.hent_logg
data:
  prioritet: [alarm, advarsel]
  sok: "dør"
  antall: 20
response_variable: logg`)}
      <p class="dempet liten">Alle felt er forklart når du velger handlingen i automasjonsredigeringen (Utvikler-verktøy → Handlinger viser dem også).</p>`;

    const knapper = `
      <p>Knapper i push-varselet kan kjøre en handling, åpne en side, kvittere eller dempe. Android viser høyst 3 knapper.</p>
      ${kode(`
action: tts_soner.varsle
data:
  message: "Garasjeporten er åpen"
  prioritet: advarsel
  knapper:
    - tittel: Lukk porten
      handling: cover.close_cover
      mal: cover.garasjeport
    - tittel: Kjør et script
      handling: script.turn_on
      mal: script.god_natt
    - tittel: Se kamera
      uri: /lovelace/kamera`)}
      <ul class="punkter">
        <li><b>handling</b> + <b>mal</b>: kjører handlingen på entiteten. Bruk <code>data</code> for ekstra felt.</li>
        <li><b>uri</b>: åpner en side i appen eller en nettadresse.</li>
        <li>Lås, porter, ventiler og alarmsentral krever at telefonen er låst opp.</li>
        <li>Knappene virker i 7 dager. Hvem som trykket, står i loggen.</li>
      </ul>`;

    const alarm = `
      <p>En alarm med <code>kvittering: true</code> gjentas på mobil og høyttalere til noen trykker <b>Kvitter</b>, i varselet, på Oversikt eller med <code>tts_soner.kvitter</code>.</p>
      ${kode(`
action: tts_soner.varsle
data:
  message: "Vannlekkasje på badet!"
  prioritet: alarm
  kvittering: true
  alarm_id: vann          # samme id erstatter en aktiv alarm
  gjenta_hvert: 2         # minutter
  maks_varighet: 60       # gi opp etter 60 min (0 = aldri)
  alarm_hoyttalere: alle  # alle | regler | valgte | av
  knapper:
    - tittel: Steng vannet
      handling: valve.close_valve
      mal: valve.hovedkran`)}
      <p>Kvitter automatisk når faren er over:</p>
      ${kode(`
triggers:
  - trigger: state
    entity_id: binary_sensor.vannsensor_bad
    to: "off"
actions:
  - action: tts_soner.kvitter
    data:
      alarm_id: vann`)}
      <p class="dempet liten"><b>Stille</b> stopper bare lyden på høyttalerne en stund. Push fortsetter til alarmen er kvittert.</p>`;

    const entiteter = [
      ["dagtid", "Dagtid", "På når det er dagtid etter oppsettet ditt (klokke, søvnsensorer eller begge). Fin som betingelse."],
      ["varsler_pa", "Høyttalervarsler", "Av = ingen meldinger på høyttalerne. Push går som vanlig."],
      ["baby_sover", "Baby sover", "Babyrommet spiller ikke, og volumet tas ned. Kan slås av og på fra automasjoner."],
      ["gjester", "Overnattingsgjester", "Overnattingsbesøk på gjesterommet: høyttaleren der spiller ikke (unntatt alarm)."],
      ["sover_gjesterom", "Sover på gjesterommet", "Dere sover selv på gjesterommet: det er stille om natta og som felles på dagtid. Det rommet gikk glipp av, spilles der om morgenen. Effektstyring kan bruke den som sove-signal for ovnen der."],
      ["testmodus", "Testmodus", "Alt spilles bare på testhøyttalerne."],
      ["julemodus", "Julemodus", "Meldingene skrives om til noe julete av en språkmodell før de leses opp. Push får originalteksten."],
      ["aktiv_alarm", "Aktiv alarm", "På så lenge en alarm venter på kvittering. Attributtet «alarmer» viser hvilke."],
      ["modus", "Modus", "Dag, natt, baby sover osv. Tekst du kan vise på et dashbord."],
      ["aktive_hoyttalere", "Aktive høyttalere", "Hvor mange som får neste melding. Attributtene viser hvilke og hvorfor."],
      ["siste_varsel", "Siste varsel", "Teksten i siste varsel, med prioritet og tid."],
      ["gjenta_siste", "Gjenta siste", "Knapp som spiller siste melding igjen. Fin på ESP-skjermen eller en fysisk knapp."],
      ["spill_nattko", "Spill nattkø nå", "Spiller det som venter i nattkøen."],
      ["kvitter_alarm", "Kvitter alarm", "Kvitterer alle aktive alarmer."],
      ["stille_alarm", "Stille alarm", "Demper alarmlyden en stund."],
    ];
    const rader = entiteter
      .map(([nokkel, navn, tekst]) => {
        const id = this._entity(nokkel);
        if (!id) return "";
        const st = this._hass.states[id];
        const verdi = st ? (st.state === "on" ? "på" : st.state === "off" ? "av" : st.state) : "–";
        return `<li class="klikkbar" data-action="mer-info" data-entity="${esc(id)}">
          <div class="navn"><b>${esc(navn)}</b><div class="dempet liten"><code>${esc(id)}</code></div><div class="liten">${esc(tekst)}</div></div>
          <div class="hoyre">${id.startsWith("button.") ? "" : `<span class="chip">${esc(verdi.length > 24 ? verdi.slice(0, 22) + "…" : verdi)}</span>`}</div></li>`;
      })
      .join("");
    const ent_del = `
      <p class="dempet liten">Trykk på en for å se historikk og attributter. Volum og klokkeslett finnes også som egne entiteter (number og time) som automasjoner kan endre.</p>
      <ul class="liste">${rader}</ul>`;

    const eksempler = `
      <h3>Bare si det på dagtid</h3>
      ${kode(`
conditions:
  - condition: state
    entity_id: ${dagtid}
    state: "on"
actions:
  - action: tts_soner.say
    data:
      message: "Posten har kommet"`)}
      <h3>Baby sover når barnevakt-kameraet ser babyen</h3>
      ${kode(`
triggers:
  - trigger: state
    entity_id: binary_sensor.krybbe_person
    to: "on"
    for: { minutes: 2 }
actions:
  - action: switch.turn_on
    target:
      entity_id: ${babySover}`)}
      <p class="dempet liten">Det samme kan gjøres uten automasjon: velg sensoren under Innstillinger → Automatikk.</p>
      <h3>Blink lyset mens en alarm er aktiv</h3>
      ${kode(`
triggers:
  - trigger: state
    entity_id: ${aktivAlarm}
    to: "on"
actions:
  - action: light.turn_on
    target:
      entity_id: light.gang
    data:
      flash: long`)}`;

    const tips = `
      <ul class="punkter">
        <li><b>Testmodus</b>: slå den på og velg testhøyttalere på Oversikt. Da spiller alt bare der, uten å forstyrre resten av huset.</li>
        <li><b>Send et prøvevarsel</b> nederst på Oversikt for å se hvordan det blir, før du lager automasjonen.</li>
        <li><b>Flytte høyttalere</b> gjør du i Høyttalere-fanen. Automasjonene trenger ikke endres.</li>
        <li><b>Samme høyttaler to ganger</b> (f.eks. Cast og Music Assistant) gir ekko. Velg bare én av dem.</li>
        <li><b>Statistikk</b> viser hvor ofte det spilles, hvor lang tid talen tar, og hvor raskt hver høyttaler starter. Bruk den til å finne trege eller ustabile høyttalere.</li>
        <li><b>Chime TTS</b> må være installert, det er den som spiller lyden.</li>
      </ul>`;

    return [
      del("slik", "mdi:information-outline", "Slik fungerer det", slik),
      del("prio", "mdi:alert-circle-outline", "Info, advarsel og alarm", prio),
      del("handlinger", "mdi:play-box-outline", "Bruk i automasjoner", handlinger),
      del("knapper", "mdi:gesture-tap-button", "Knapper i push-varselet", knapper),
      del("alarm", "mdi:alarm-light-outline", "Alarmer som må kvitteres", alarm),
      del("enhetsvakt", "mdi:shield-check-outline", "Enhetsvakt", this._infoEnhetsvakt(kode)),
      del("entiteter", "mdi:format-list-bulleted", "Entiteter du kan bruke", ent_del),
      del("eksempler", "mdi:lightbulb-on-outline", "Flere eksempler", eksempler),
      del("tips", "mdi:star-outline", "Tips", tips),
    ].join("");
  }

  // ------------------------------------------------------------ fane: varsler

  // ------------------------------------------------------------ fane: alarmliste

  _alarmRader() {
    return this._info?.alarm_list || [];
  }

  // Tallet på fanen: hvor mange som ikke er kvittert. Blinker når noe er nytt.
  _alarmTeller() {
    const rader = this._alarmRader();
    const ukvittert = rader.filter((r) => r.status !== "kvittert").length;
    if (!ukvittert) return "";
    const ny = rader.find((r) => r.status === "ny");
    const klasse = ny ? `ny ${ny.prioritet === "alarm" ? "bad" : "warn"}` : "normal";
    return `<span class="al-teller ${klasse}">${ukvittert}</span>`;
  }

  _alarmlisteKort() {
    const rader = this._alarmRader().filter((r) => r.status !== "kvittert");
    // Alarmer som gjentas, står allerede i «Aktiv alarm».
    const aktive = new Set((this._info.alarms || []).map((a) => a.id));
    const andre = rader.filter((r) => !aktive.has(r.id));
    if (!andre.length) return "";
    const nye = andre.filter((r) => r.status === "ny").length;
    const tekst = [nye ? `${nye} aktiv${nye === 1 ? "" : "e"}` : "", andre.length - nye ? `${andre.length - nye} gått over` : ""].filter(Boolean).join(" og ");
    return `<section class="kort"><header><ha-icon icon="mdi:bell-alert-outline"></ha-icon><h2>Alarmliste</h2></header>
      <ul class="alarmer"><li><span>${esc(tekst)}, ikke kvittert.</span><button class="knapp primar" data-action="fane" data-view="alarmliste"><ha-icon icon="mdi:bell-alert-outline"></ha-icon>Åpne alarmlista</button></li></ul></section>`;
  }

  _alarmlisteFane() {
    const f = this._alFilter;
    const alle = this._alarmRader();
    const rader = alle.filter((r) => (f.prio === "alle" || r.prioritet === f.prio) && (!f.ukvittert || r.status !== "kvittert"));
    const telle = (prio) => alle.filter((r) => prio === "alle" || r.prioritet === prio).length;
    const valg = [["alle", "Alle", "mdi:format-list-bulleted", ""], ["alarm", "Alarmer", PRIO.alarm.ikon, "bad"], ["advarsel", "Advarsler", PRIO.advarsel.ikon, "warn"]]
      .map(([k, navn, ikon, klasse]) => `<button class="chip knapp-chip ${klasse} ${f.prio === k ? "pa" : ""}" data-action="al-filter" data-prio="${k}"><ha-icon icon="${ikon}"></ha-icon>${navn} (${telle(k)})</button>`)
      .join("");
    const ukvittert = alle.filter((r) => r.status !== "kvittert").length;
    const liste = rader.length
      ? `<ul class="al-liste">${rader.map((r) => this._alarmRad(r)).join("")}</ul>`
      : `<p class="dempet">${alle.length ? "Ingen med dette filteret." : "Ingen advarsler eller alarmer. Alt er i orden."}</p>`;
    return `<section class="kort">
      <header><ha-icon icon="mdi:bell-alert-outline"></ha-icon><h2>Alarmliste</h2></header>
      <div class="filter">${valg}
        <button class="chip knapp-chip ${f.ukvittert ? "pa" : ""}" data-action="al-ukvittert"><ha-icon icon="mdi:bell-ring-outline"></ha-icon>Bare ukvitterte</button>
        ${ukvittert ? `<button class="knapp primar al-alle" data-action="kvitter"><ha-icon icon="mdi:check-all"></ha-icon>Kvitter alle (${ukvittert})</button>` : ""}</div>
      ${liste}
    </section>
    ${this._alarmHistorikk()}
    <section class="kort"><header><ha-icon icon="mdi:palette-outline"></ha-icon><h2>Slik leser du lista</h2></header>
      <ul class="al-liste al-forklaring">
        <li class="al-rad ny bad"><span class="al-lampe"></span><div><b>Blinker</b><div class="liten">Aktiv og ikke kvittert. Rødt er alarm, gult er advarsel.</div></div></li>
        <li class="al-rad normal"><span class="al-lampe"></span><div><b>Lyseblå</b><div class="liten">Gikk over av seg selv før noen kvitterte. Forsvinner når den kvitteres.</div></div></li>
        <li class="al-rad kvittert bad"><span class="al-lampe"></span><div><b>Fast farge</b><div class="liten">Kvittert, men feilen er der fortsatt. Forsvinner når den er borte.</div></div></li>
      </ul>
      <p class="dempet liten">Advarsler og alarmer fra automasjonene, brannalarmen og enhetsvakten havner her. I <code>tts_soner.varsle</code> kan du velge en entitet under «Alarmlista», så vet lista når feilen er borte. Uten entitet forsvinner raden når den kvitteres. <code>tts_soner.normal</code> sier fra at en feil er borte.</p>
    </section>`;
  }

  _alarmHistorikk() {
    const f = this._alFilter;
    const alle = (this._info?.alarm_history || []).filter((h) => f.prio === "alle" || h.prioritet === f.prio);
    const NAVN = { kom: "Kom", "kom igjen": "Kom igjen", kvittert: "Kvittert", normal: "Gikk over" };
    const rader = alle
      .map((h) => {
        const p = PRIO[h.prioritet] || PRIO.advarsel;
        const apen = this._apen.has(`al-${h.id}-${h.slutt}`);
        const kvittert = h.kvittert ? `${klokke(h.kvittert)}${h.kvittert_av ? ` av ${esc(h.kvittert_av)}` : ""} <span class="dempet">(etter ${varighet(h.til_kvittert_sek)})</span>` : `<span class="dempet">ikke kvittert</span>`;
        const hendelser = apen
          ? `<tr class="al-hist-detaljer"><td colspan="5"><ul>${(h.hendelser || []).map((e) => `<li>${dato(e.tid)} · ${esc(NAVN[e.hva] || e.hva)}${e.av ? ` av ${esc(e.av)}` : ""}</li>`).join("")}</ul></td></tr>`
          : "";
        return `<tr class="al-hist ${p.klasse}" data-action="al-hist" data-id="${esc(`al-${h.id}-${h.slutt}`)}">
          <td><span class="al-lampe"></span></td>
          <td><b>${esc(h.tittel || h.melding)}</b>${h.antall > 1 ? ` <span class="dempet">(${h.antall} ganger)</span>` : ""}</td>
          <td class="nowrap">${dato(h.start)}</td>
          <td class="tall-kol nowrap">${varighet(h.aktiv_sek)}</td>
          <td class="nowrap">${kvittert}</td></tr>${hendelser}`;
      })
      .join("");
    const innhold = alle.length
      ? `<div class="tabell-rull"><table class="stat-tabell al-hist-tabell"><thead><tr><th></th><th>Alarm</th><th>Kom</th><th class="tall-kol">Aktiv i</th><th>Kvittert</th></tr></thead><tbody>${rader}</tbody></table></div>
         <p class="dempet liten">Trykk på en rad for alt som skjedde. Historikken beholdes like lenge som varselloggen.</p>`
      : `<p class="dempet">Ingen ferdige alarmer ennå.</p>`;
    return `<section class="kort"><header><ha-icon icon="mdi:history"></ha-icon><h2>Historikk</h2></header>${innhold}</section>`;
  }

  _alarmRad(r) {
    const p = PRIO[r.prioritet] || PRIO.advarsel;
    const kilde = { brann: "Brannalarm", enhetsvakt: "Enhetsvakt" }[r.kilde];
    const tilstand = {
      ny: "Aktiv, ikke kvittert",
      normal: `Gikk over ${dato(r.normal)}, ikke kvittert`,
      kvittert: `Kvittert ${dato(r.kvittert)}${r.kvittert_av ? ` av ${esc(r.kvittert_av)}` : ""}, fortsatt aktiv`,
    }[r.status];
    const detaljer = [
      tilstand,
      `Kom ${dato(r.start)}`,
      r.antall > 1 ? `${r.antall} ganger, sist ${dato(r.sist)}` : "",
      kilde || "",
    ].filter(Boolean).join(" · ");
    const tittel = r.tittel ? `<b>${esc(r.tittel)}</b><div>${esc(r.melding)}</div>` : `<b>${esc(r.melding)}</b>`;
    const knapp = r.status === "kvittert" ? "" : `<button class="knapp primar" data-action="kvitter" data-id="${esc(r.id)}"><ha-icon icon="mdi:check"></ha-icon>Kvitter</button>`;
    return `<li class="al-rad ${r.status} ${p.klasse}"><span class="al-lampe" title="${esc(p.navn)}"></span>
      <div class="al-tekst">${tittel}<div class="dempet liten">${detaljer}</div></div>${knapp}</li>`;
  }

  _varselFane() {
    const f = this._filter;
    const chips = Object.entries(PRIO)
      .map(([k, p]) => `<button class="chip knapp-chip ${p.klasse} ${f.prio.has(k) ? "pa" : ""}" data-action="prio" data-prio="${k}"><ha-icon icon="${p.ikon}"></ha-icon>${p.navn}</button>`)
      .join("");
    const perioder = PERIODER.map(([v, n]) => `<option value="${v}" ${f.dager === v ? "selected" : ""}>${n}</option>`).join("");
    const logg = this._logg;
    let liste;
    if (logg === null) liste = `<p class="dempet">Laster …</p>`;
    else if (!logg.length) liste = `<p class="dempet">Ingen varsler med dette filteret.</p>`;
    else
      liste = `<div class="logg-topp"><p class="dempet liten">${logg.length} varsler${logg.length >= 300 ? " (de 300 nyeste)" : ""}</p>
        ${f.sok.trim() && this._erAdmin() ? `<button class="knapp ${this._slettKlar === "alle" ? "fare" : ""}" data-action="slett-viste"><ha-icon icon="mdi:delete-sweep-outline"></ha-icon>${this._slettKlar === "alle" ? (logg.length === 1 ? "Trykk igjen for å slette" : `Trykk igjen for å slette ${logg.length}`) : (logg.length === 1 ? "Slett varselet som vises" : `Slett de ${logg.length} som vises`)}</button>` : ""}</div>
        <ul class="logg">${logg.map((v) => this._loggRad(v)).join("")}</ul>`;
    return `<section class="kort">
      <header><ha-icon icon="mdi:history"></ha-icon><h2>Varsler</h2></header>
      <div class="filter">${chips}<select data-change="periode">${perioder}</select>
        <input type="search" placeholder="Søk i meldinger …" value="${esc(f.sok)}" data-input="sok-logg"></div>
      ${liste}
      <p class="dempet liten">Loggen finnes også i Kalender i sidemenyen (Varsler info, advarsel og alarm).</p>
    </section>`;
  }

  _loggRad(v) {
    const p = PRIO[v.prioritet] || PRIO.info;
    const apen = this._apen.has(v.id);
    const push = (v.push || []).map(mottakerNavn).join(", ");
    const hoyttalere = { spilt: "spilt", i_ko: "spilt", nattko: "lagt i nattkø", ikke_spilt: "ikke spilt", ikke_bedt_om: "ikke bedt om" }[v.hoyttalere] || v.hoyttalere || "";
    const hendelser = (v.hendelser || [])
      .map((h) => `<li>${klokke(h.tid)} ${esc(h.hva)}${h.resultat ? `: ${esc(h.resultat)}` : ""}${h.av ? ` <span class="dempet">(${esc(h.av)})</span>` : ""}</li>`)
      .join("");
    const detaljer = apen
      ? `<div class="detaljer">
          ${v.tittel ? `<div><b>Tittel:</b> ${esc(v.tittel)}</div>` : ""}
          <div><b>Push:</b> ${push ? esc(push) : "ingen"}</div>
          <div><b>Høyttalere:</b> ${esc(hoyttalere) || "–"}</div>
          ${v.alarm_id ? `<div><b>Alarm-id:</b> ${esc(v.alarm_id)}</div>` : ""}
          ${v.bilde ? `<div><b>Bilde:</b> ${esc(v.bilde)}</div>` : ""}
          ${hendelser ? `<ul class="hendelser">${hendelser}</ul>` : ""}
          ${this._erAdmin() ? `<div class="slett-rad"><button class="knapp ${this._slettKlar === v.id ? "fare" : ""}" data-action="slett-varsel" data-id="${esc(v.id)}">
            <ha-icon icon="mdi:delete-outline"></ha-icon>${this._slettKlar === v.id ? "Trykk igjen for å slette" : "Slett"}</button></div>` : ""}
        </div>`
      : "";
    const merker = [];
    if (push) merker.push(`<ha-icon icon="mdi:cellphone" title="Push"></ha-icon>`);
    if (v.hoyttalere === "spilt" || v.hoyttalere === "i_ko") merker.push(`<ha-icon icon="mdi:volume-high" title="Høyttalere"></ha-icon>`);
    if (v.hoyttalere === "nattko") merker.push(`<ha-icon icon="mdi:sleep" title="Nattkø"></ha-icon>`);
    if ((v.hendelser || []).length) merker.push(`<ha-icon icon="mdi:gesture-tap" title="Hendelser"></ha-icon>`);
    return `<li class="${p.klasse} ${apen ? "apen" : ""}" data-action="apne" data-id="${esc(v.id)}">
      <div class="topp"><ha-icon class="prio" icon="${p.ikon}"></ha-icon><div class="tekst"><b>${esc(v.melding)}</b>
      <div class="dempet liten">${dato(v.tid)} · ${p.navn}</div></div><div class="merker">${merker.join("")}</div></div>${detaljer}</li>`;
  }


  // ------------------------------------------------------------ fane: enhetsvakt

  _enhetsvaktFane() {
    const w = this._info.watch || { grupper: [] };
    return this._evStatus(w) + this._evIgnorert(w);
  }

  _evStatusTekst(g, w) {
    if (g.modus === "daglig") {
      if (g.varslet) return ["Med i samlemelding", ""];
      return g.klar ? ["I neste samlemelding", "info"] : ["Venter", ""];
    }
    if (g.varslet) return ["Varslet", "warn"];
    if (!g.klar) return ["Venter", ""];
    if (!w.pa || w.mangler_mottakere) return ["Vakten er av", ""];
    return w.i_oppstart ? ["Venter på oppstart", ""] : ["Sendes nå", "warn"];
  }

  _evRad(g, w) {
    const k = EV_NAVN[g.kategori] || { navn: g.kategori, ikon: "mdi:alert" };
    const [status, klasse] = this._evStatusTekst(g, w);
    const ider = g.entiteter.map((e) => e.entity_id);
    const tittel = g.enhet || g.entiteter[0]?.navn || ider[0];
    const sensorer = g.enhet ? g.entiteter.map((e) => esc(e.navn)).join(", ") : "";
    const menyApen = this._evMeny === g.nokkel;
    const valg = [
      `<button class="knapp" data-action="ev-ignorer" data-type="sensor" data-ids="${esc(ider.join(","))}">Bare ${ider.length === 1 ? "denne sensoren" : `disse ${ider.length} sensorene`}</button>`,
      g.enhet_id ? `<button class="knapp" data-action="ev-ignorer" data-type="enhet" data-ids="${esc(g.enhet_id)}">Hele enheten</button>` : "",
      g.omrade_id ? `<button class="knapp" data-action="ev-ignorer" data-type="omrade" data-ids="${esc(g.omrade_id)}">Hele rommet «${esc(g.rom || g.omrade_id)}»</button>` : "",
      g.plattform ? `<button class="knapp" data-action="ev-ignorer" data-type="integrasjon" data-ids="${esc(g.plattform)}">Hele integrasjonen «${esc(g.integrasjon || g.plattform)}»</button>` : "",
      `<button class="knapp" data-action="ev-meny" data-nokkel="">Avbryt</button>`,
    ].join("");
    return `<li class="${menyApen ? "ev-apen" : ""}">
      <ha-icon icon="${k.ikon}" class="${g.kategori === "sikkerhet" ? "bad-ikon" : ""}"></ha-icon>
      <div><b>${esc(tittel)}</b>
        <div class="dempet liten">${esc([k.navn, `siden ${dato(g.siden)}`, g.integrasjon].filter(Boolean).join(" · "))}</div>
        ${sensorer ? `<div class="liten">${sensorer}</div>` : ""}</div>
      <div class="hoyre"><span class="chip ${klasse}">${esc(status)}</span>
        <button class="knapp" data-action="ev-apne" data-enhet="${esc(g.enhet_id || "")}" data-entity="${esc(ider[0])}">Åpne</button>
        <button class="knapp" data-action="ev-meny" data-nokkel="${esc(g.nokkel)}" ${this._lagrer ? "disabled" : ""}>Ignorer<ha-icon icon="${menyApen ? "mdi:chevron-up" : "mdi:chevron-down"}"></ha-icon></button></div>
      ${menyApen ? `<div class="ev-meny"><span class="dempet liten">Ignorer:</span>${valg}</div>` : ""}
    </li>`;
  }

  _evStatus(w) {
    const alle = (w.grupper || []).filter((g) => g.modus !== "av");
    const skjult = (w.grupper || []).length - alle.length;
    const filter = this._evFilter || "alle";
    const sok = (this._evSok || "").trim().toLowerCase();
    const treff = (g) =>
      !sok || [g.enhet, g.rom, g.integrasjon, ...g.entiteter.map((e) => e.navn)].some((t) => t && t.toLowerCase().includes(sok));
    const synlige = alle.filter((g) => (filter === "alle" || g.kategori === filter) && treff(g));

    const linjer = [];
    if (!w.pa) linjer.push(`<li><span><b>Enhetsvakten er av.</b> Den ser etter feil, men sender ingen varsler.</span>
      <button class="knapp" data-action="fane" data-view="innstillinger" data-til="ev">Slå på under Innstillinger</button></li>`);
    else if (w.mangler_mottakere) linjer.push(`<li><span><b>Ingen mottakere er valgt</b>, så ingen varsler sendes.</span>
      <button class="knapp" data-action="fane" data-view="innstillinger" data-til="ev">Velg mottakere</button></li>`);
    else if (w.i_oppstart) linjer.push(`<li><span><b>Starter opp.</b> Venter til ${esc(klokke(w.oppstart_til))} før noe varsles, så alt rekker å koble til etter omstart.</span></li>`);

    const antall = (k) => alle.filter((g) => k === "alle" || g.kategori === k).length;
    const chips = [["alle", "Alle"], ...EV_KAT.map(([k, navn]) => [k, navn])]
      .filter(([k]) => k === "alle" || antall(k))
      .map(([k, navn]) => `<button class="chip knapp-chip ${filter === k ? "pa" : ""}" data-action="ev-filter" data-filter="${k}">${esc(navn)} ${antall(k)}</button>`)
      .join("");
    const verktoy = alle.length
      ? `<div class="filter ev-filter">${chips}<input type="search" placeholder="Søk etter enhet, rom eller sensor …" value="${esc(this._evSok || "")}" data-input="ev-sok"></div>`
      : "";

    // Gruppert per rom, rom med flest feil først; uten rom sist.
    const rom = new Map();
    for (const g of synlige) {
      const nokkel = g.omrade_id || "";
      if (!rom.has(nokkel)) rom.set(nokkel, { navn: g.rom || "Uten rom", id: g.omrade_id, grupper: [] });
      rom.get(nokkel).grupper.push(g);
    }
    const romListe = [...rom.values()].sort((a, b) => (!a.id) - (!b.id) || b.grupper.length - a.grupper.length || a.navn.localeCompare(b.navn, "nb"));
    const deler = romListe
      .map((r) => `<div class="ev-rom"><h3>${esc(r.navn)} <span class="dempet">(${r.grupper.length})</span></h3>
          ${r.id && r.grupper.length > 1 ? `<button class="knapp liten-knapp" data-action="ev-ignorer" data-type="omrade" data-ids="${esc(r.id)}" ${this._lagrer ? "disabled" : ""}>Ignorer rommet</button>` : ""}</div>
        <ul class="liste ev-liste">${r.grupper.map((g) => this._evRad(g, w)).join("")}</ul>`)
      .join("");
    const tom = alle.length
      ? `<p class="dempet">Ingen treff.</p>`
      : `<ul class="liste"><li><span class="ok"><ha-icon icon="mdi:check-circle-outline"></ha-icon>Alt virker.</span></li></ul>`;
    const neste = w.neste_samle ? `Neste samlemelding ${esc(dato(w.neste_samle))}.` : "";
    const sist = w.sist_skannet ? `Sjekket ${esc(klokke(w.sist_skannet))}.` : "";
    return `<section class="kort"><header><ha-icon icon="${alle.length ? "mdi:shield-alert-outline" : "mdi:shield-check-outline"}"></ha-icon><h2>Akkurat nå</h2>
        <span class="merke">${alle.length} feil</span></header>
      ${linjer.length ? `<ul class="liste kom-i-gang">${linjer.join("")}</ul>` : ""}
      ${verktoy}
      ${deler || tom}
      <p class="dempet liten">${[sist, neste, skjult ? `${skjult} feil i kategorier som er slått av, vises ikke.` : ""].filter(Boolean).join(" ")}
        En enhet regnes som frakoblet først når hele enheten er nede. «Ignorer» gjør at enhetsvakten aldri varsler om det du velger.</p>
      <div class="ev-send"><button class="knapp" data-action="ev-samle" data-alle="0"><ha-icon icon="mdi:send"></ha-icon>Send samlemelding nå</button>
        <button class="knapp" data-action="ev-samle" data-alle="1">Send med alt som er nede</button>
        <span class="mellom"></span>
        <button class="knapp" data-action="fane" data-view="innstillinger" data-til="ev"><ha-icon icon="mdi:cog-outline"></ha-icon>Innstillinger</button></div></section>`;
  }

  _evGenerelt() {
    const endret = (k) => (k in this._utkast ? "endret" : "");
    const pa = !!this._verdi("ev_pa");
    const valgte = new Set(this._verdi("ev_mottakere") || []);
    const mottakere = (this._info.recipients || [])
      .filter((m) => m.mobil || valgte.has(m.id))
      .map((m) => `<button class="chip knapp-chip ${valgte.has(m.id) ? "pa" : ""}" data-action="ev-mottaker" data-id="${esc(m.id)}">${esc(mottakerNavn(m.id))}</button>`)
      .join("");
    const samlePa = !!this._verdi("ev_samle_pa");
    const tid = String(this._verdi("ev_samle_tid") || "18:00").slice(0, 5);
    const mangler = !valgte.size;
    return `<section class="kort" id="ev-innstillinger"><header><ha-icon icon="mdi:shield-check-outline"></ha-icon><h2>Enhetsvakt</h2></header>
      <p class="dempet liten">Varsler når utstyr slutter å virke. Hva som ikke virker akkurat nå, ser du under fanen «Enhetsvakt».</p>
      <div class="skjema">
        <div class="felt ${endret("ev_mottakere")}"><label>Mottakere</label><div class="chips">${mottakere || `<span class="dempet liten">Fant ingen mobiler.</span>`}</div>
          <div class="dempet liten ${mangler ? "advar-tekst" : ""}">${mangler ? "Velg minst én mottaker. Enhetsvakten sender aldri til alle." : "Bare disse får varsler fra enhetsvakten."}</div></div>
        <div class="felt ${endret("ev_pa")}"><label class="hake stor-hake"><input type="checkbox" data-change="felt" data-key="ev_pa" ${pa ? "checked" : ""} ${mangler && !pa ? "disabled" : ""}>
          <span>Enhetsvakt er på<div class="dempet liten">Varsler med push. Spilles ikke på høyttalerne, med mindre du gir en kategori prioritet advarsel eller alarm.</div></span></label></div>
        <div class="felt ${endret("ev_lagre")}"><label class="hake"><input type="checkbox" data-change="felt" data-key="ev_lagre" ${this._verdi("ev_lagre") ? "checked" : ""}>
          <span>Lagre i varselloggen<div class="dempet liten">Uten haken vises enhetsvaktens varsler ikke i Varsellogg eller «Siste varsel». De sendes som vanlig.</div></span></label></div>
        <div class="felt ${endret("ev_samle_pa")} ${endret("ev_samle_tid")}"><label class="hake stor-hake"><input type="checkbox" data-change="felt" data-key="ev_samle_pa" ${samlePa ? "checked" : ""}>
          <span>Daglig samlemelding kl. <input class="ev-tid" type="time" value="${esc(tid)}" data-change="felt" data-key="ev_samle_tid" ${samlePa ? "" : "disabled"}>
          <div class="dempet liten">Én melding med det som er nytt siden sist, for kategorier med «Daglig samlemelding». Kommer bare når noe nytt har falt ut. Uten haken sendes ingen samlemelding.</div></span></label></div>
      </div>${this._lagreKnapper("enhetsvakt")}</section>`;
  }

  _evKategorier() {
    const endret = (k) => (k in this._utkast ? "endret" : "");
    const kontroller = (k) => {
      const mk = `ev_${k}_modus`, pk = `ev_${k}_prioritet`, vk = `ev_${k}_vent`;
      const modus = this._verdi(mk) || "straks";
      const prio = this._verdi(pk) || "info";
      return {
        modus: `<select class="${endret(mk)}" data-change="felt" data-key="${mk}" aria-label="Varsling">${EV_MODUS.map(([v, t]) => `<option value="${v}" ${v === modus ? "selected" : ""}>${t}</option>`).join("")}</select>`,
        prio: `<select class="${endret(pk)}" data-change="felt" data-key="${pk}" aria-label="Prioritet" ${modus === "av" ? "disabled" : ""}>${PRIO_REKKE.map((p) => `<option value="${p}" ${p === prio ? "selected" : ""}>${PRIO[p].navn}</option>`).join("")}</select>`,
        vent: `<div class="tall ${endret(vk)}"><input class="smal" type="number" min="0" max="1440" step="1" value="${esc(this._verdi(vk) ?? "")}" data-change="felt" data-key="${vk}" aria-label="Vent før varsel" ${modus === "av" ? "disabled" : ""}><span>min</span></div>`,
      };
    };
    const kat = (ikon, navn, tekst) => `<div class="ev-kat"><ha-icon icon="${ikon}"></ha-icon><div><b>${navn}</b><div class="dempet liten">${tekst}</div></div></div>`;
    const innhold = this._narrow
      ? `<div class="ev-kort">${EV_KAT.map(([k, navn, ikon, tekst]) => {
          const c = kontroller(k);
          return `<div class="ev-kat-kort">${kat(ikon, navn, tekst)}
            <label>Varsling ${c.modus}</label><label>Prioritet ${c.prio}</label><label>Vent før varsel ${c.vent}</label></div>`;
        }).join("")}</div>`
      : `<div class="tabell-rull"><table class="stat-tabell ev-tabell"><thead><tr><th></th><th>Varsling</th><th>Prioritet</th><th>Vent før varsel</th></tr></thead><tbody>${EV_KAT.map(([k, navn, ikon, tekst]) => {
          const c = kontroller(k);
          return `<tr><td>${kat(ikon, navn, tekst)}</td><td>${c.modus}</td><td>${c.prio}</td><td>${c.vent}</td></tr>`;
        }).join("")}</tbody></table></div>`;
    const utenEnhet = !!this._verdi("ev_uten_enhet");
    return `<section class="kort"><header><ha-icon icon="mdi:format-list-checks"></ha-icon><h2>Enhetsvakt: hva den passer på</h2></header>
      ${innhold}
      <div class="skjema"><div class="felt ${endret("ev_uten_enhet")}"><label class="hake"><input type="checkbox" data-change="felt" data-key="ev_uten_enhet" ${utenEnhet ? "checked" : ""}>
        <span>Ta med frakoblede sensorer uten enhet<div class="dempet liten">F.eks. malsensorer, grupper og TTS-grupper. De er ofte utilgjengelige med vilje.</div></span></label></div></div>
      <p class="dempet liten">«Vent før varsel» er hvor lenge feilen må vare, så korte blink ikke gir varsel. Er det mer enn ${3} nye feil av samme type på én gang, kommer de i ett varsel. Når feilen er rettet, fjernes varselet fra telefonene.</p>
      ${this._lagreKnapper("enhetsvakt")}</section>`;
  }

  _evIgnorert(w) {
    const rad = (type, id, navn, under) => `<li><div><b>${esc(navn)}</b>${under ? `<div class="dempet liten">${esc(under)}</div>` : ""}</div>
      <button class="knapp" data-action="ev-ta-med" data-type="${type}" data-id="${esc(id)}" ${this._lagrer ? "disabled" : ""}>Ta med igjen</button></li>`;
    const enheter = (w.ignorert_enheter || []).map((e) => rad("enhet", e.id, e.navn, "Hele enheten"));
    const rom = (w.ignorert_omrader || []).map((a) => rad("omrade", a.id, a.navn, "Hele rommet"));
    const integrasjoner = (w.ignorert_integrasjoner || []).map((i) => rad("integrasjon", i.id, i.navn, "Hele integrasjonen"));
    const sensorer = (this._verdi("ev_unntak") || []).map((id) =>
      rad("sensor", id, this._entitetNavn(id), [this._entitetRom(id), this._entitetTilstand(id)].filter(Boolean).join(" · ")));
    const del = (tittel, rader) => (rader.length ? `<h3>${tittel} <span class="dempet">(${rader.length})</span></h3><ul class="liste">${rader.join("")}</ul>` : "");
    const totalt = enheter.length + rom.length + integrasjoner.length + sensorer.length;
    const felt = this._finnFelt("ev_unntak");
    const liste = this._verdi("ev_unntak") || [];
    const sok = felt
      ? `<div class="skjema"><div class="felt ${"ev_unntak" in this._utkast ? "endret" : ""}"><label>Legg til en sensor</label>${this._entitetVelger(felt, liste, true)}</div></div>
        ${"ev_unntak" in this._utkast ? this._lagreKnapper("enhetsvakt") : ""}`
      : "";
    return `<section class="kort"><header><ha-icon icon="mdi:eye-off-outline"></ha-icon><h2>Ignorert</h2><span class="merke">${totalt}</span></header>
      <p class="dempet liten">Enhetsvakten varsler aldri om disse. Bruk det for ting som er av med vilje, f.eks. hageutstyr om vinteren.</p>
      ${totalt ? del("Enheter", enheter) + del("Rom", rom) + del("Integrasjoner", integrasjoner) + del("Sensorer", sensorer) : `<p class="dempet">Ingenting er ignorert.</p>`}
      ${sok}</section>`;
  }

  // ------------------------------------------------------------ fane: innstillinger

  _innstillingFane() {
    const seksjoner = (this._info.sections || []).filter((s) => s.name !== "enhetsvakt").map((s) => this._seksjon(s)).join("");
    return this._pushSeksjon() + seksjoner + this._evGenerelt() + this._evKategorier() +
      `<p class="dempet liten midt">Endringer lagres i integrasjonens oppsett, akkurat som under Enheter og tjenester → TTS-soner → Konfigurer.</p>`;
  }

  _lagreKnapper(navn) {
    if (!this._seksjonEndret(navn)) return "";
    return `<div class="seksjon-lagre"><button class="knapp" data-action="angre-seksjon" data-seksjon="${navn}">Angre</button>
      <button class="knapp primar" data-action="lagre-seksjon" data-seksjon="${navn}" ${this._lagrer ? "disabled" : ""}>Lagre</button></div>`;
  }

  _pushSeksjon() {
    const valgte = new Set(this._verdi("mottakere") || []);
    const rader = (this._info.recipients || [])
      .map((m) => {
        const bryter = this._entity(`push_${m.id}`);
        const pa = bryter ? this._hass.states[bryter]?.state === "on" : null;
        const os = m.os ? `<span class="merke">${OS_NAVN[m.os]}</span>` : m.mobil ? `<span class="merke dempet">ukjent</span>` : "";
        return `<li>
          <label class="hake stor-hake"><input type="checkbox" data-action="mottaker" data-id="${esc(m.id)}" ${valgte.has(m.id) ? "checked" : ""}>
            <span><b>${esc(mottakerNavn(m.id))}</b> ${os}<div class="dempet liten">notify.${esc(m.id)}${m.finnes ? "" : " · finnes ikke lenger"}${pa === false ? " · push er slått av" : ""}</div></span></label>
          ${valgte.has(m.id) && m.finnes ? `<button class="knapp" data-action="test-push" data-id="${esc(m.id)}">Test</button>` : ""}
        </li>`;
      })
      .join("");
    return `<section class="kort"><header><ha-icon icon="mdi:cellphone-message"></ha-icon><h2>Push-mottakere</h2></header>
      <p class="dempet liten">Android og iPhone finnes automatisk, og hver får riktige felter (bilde, knapper, kritisk alarm).</p>
      <ul class="liste">${rader || `<li class="dempet">Fant ingen notify-handlinger.</li>`}</ul>${this._lagreKnapper("push")}</section>`;
  }

  _seksjon(s) {
    if (s.name === "lyd") return this._lydSeksjon(s);
    const [tittel, ikon] = SEKSJON_NAVN[s.name] || [s.name, "mdi:cog"];
    const felt = s.fields.map((f) => this._felt(f)).join("");
    return `<section class="kort"><header><ha-icon icon="${ikon}"></ha-icon><h2>${tittel}</h2></header>
      <div class="skjema">${felt}</div>${this._lagreKnapper(s.name)}</section>`;
  }

  // ------------------------------------------------------------ lyd og stemme

  async _hentMotorer() {
    if (this._tts.motorer || this._tts.henter || !this._hass) return;
    this._tts.henter = true;
    try {
      const svar = await this._hass.callWS({ type: "tts/engine/list" });
      this._tts.motorer = svar.providers || [];
    } catch (err) {
      this._tts.motorer = [];
    }
    this._tts.henter = false;
    this._planlegg(true);
  }

  _motor(id) {
    if (!id) return null;
    const bar = String(id).replace(/^tts\./, "");
    return (this._tts.motorer || []).find((m) => m.engine_id === id || m.engine_id === `tts.${bar}` || m.engine_id === bar) || null;
  }

  _sprakNavn(kode) {
    try {
      const navn = new Intl.DisplayNames(["nb"], { type: "language" }).of(String(kode).replace("_", "-"));
      return navn ? navn.charAt(0).toUpperCase() + navn.slice(1) : kode;
    } catch (_e) {
      return kode;
    }
  }

  // Språk motoren kan; Edge blander stemmenavn inn i lista, de tas ut her.
  _sprakListe(motor) {
    const liste = (motor?.supported_languages || []).filter((l) => !/Neural$/.test(l) && l.split(/[-_]/).length <= 2);
    const norsk = (l) => (/^(nb|no|nn)([-_]|$)/i.test(l) ? 0 : 1);
    return [...new Set(liste)].sort((a, b) => norsk(a) - norsk(b) || this._sprakNavn(a).localeCompare(this._sprakNavn(b), "nb"));
  }

  _gjettSprak(motor) {
    const liste = this._sprakListe(motor);
    return liste.find((l) => /^nb[-_]/i.test(l)) || liste.find((l) => /^(nb|no)([-_]|$)/i.test(l)) || liste[0] || "";
  }

  _stemmer(motor, sprak) {
    if (!motor || !sprak) return null;
    const nokkel = `${motor.engine_id}|${sprak}`;
    if (nokkel in this._tts.stemmer) return this._tts.stemmer[nokkel];
    if (!this._tts.henterStemmer.has(nokkel)) {
      this._tts.henterStemmer.add(nokkel);
      this._hass
        .callWS({ type: "tts/engine/voices", engine_id: motor.engine_id, language: sprak })
        .then((svar) => {
          let stemmer = (svar.voices || []).map((v) => ({ id: v.voice_id, navn: v.name }));
          if (!stemmer.length) {
            // Edge TTS: stemmene står i språklista (nb-NO-PernilleNeural).
            stemmer = (motor.supported_languages || [])
              .filter((l) => l.startsWith(`${sprak}-`) && /Neural$/.test(l))
              .map((l) => ({ id: l, navn: l.slice(sprak.length + 1).replace(/Neural$/, "").replace(/Multilingual$/, " (flerspråklig)") }));
          }
          this._tts.stemmer[nokkel] = stemmer;
        })
        .catch(() => {
          this._tts.stemmer[nokkel] = [];
        })
        .finally(() => this._planlegg(true));
    }
    return null;
  }

  _provHoyttalere() {
    const v = this._info.values;
    const brukt = new Set([...(v.testhoyttalere || []), v.testhoyttaler, ...["felles", "soverom", "babyrom", "gjesterom", "ekstra"].flatMap((k) => v[k] || [])].filter(Boolean));
    const liste = (this._info.speakers || []).filter((h) => brukt.has(h.entity_id) && !h.borte);
    const forst = [...(v.testhoyttalere || []), v.testhoyttaler].filter(Boolean);
    liste.sort((a, b) => (forst.includes(b.entity_id) ? 1 : 0) - (forst.includes(a.entity_id) ? 1 : 0));
    return liste;
  }

  async _spillProve(d) {
    const pa = this._provPa || this._provHoyttalere()[0]?.entity_id;
    if (!pa) {
      this._vis("Velg en høyttaler å prøve på", true);
      return;
    }
    let rolle = d.rolle || "hoved";
    if (d.prioritet && this._verdi("tts_reserve") && (this._verdi("reserve_direkte") || []).includes(d.prioritet)) rolle = "reserve";
    const [mk, sk, vk] = rolle === "reserve" ? ["tts_reserve", "reserve_language", "reserve_voice"] : ["tts_platform", "language", "voice"];
    const melding = { type: "tts_soner/prov", entity_id: pa, prioritet: d.prioritet || "info" };
    const motor = this._verdi(mk);
    if (!motor) {
      this._vis("Velg en stemmemotor først", true);
      return;
    }
    melding.motor = motor;
    melding.sprak = this._verdi(sk) || null;
    melding.stemme = this._verdi(vk) || null;
    if (d.prioritet) {
      const chimeNokkel = { info: "chime_info", advarsel: "chime_advarsel", alarm: "chime_alarm" }[d.prioritet];
      melding.chime = this._verdi(chimeNokkel) ?? null;
      const tempo = Number(this._verdi(`tempo_${d.prioritet}`));
      if (tempo) melding.tempo = tempo;
      melding.melding = { info: "Vaskemaskinen er ferdig.", advarsel: "Ytterdøra har stått åpen i ti minutter.", alarm: "Vannlekkasje på badet!" }[d.prioritet];
    } else {
      melding.chime = "";
    }
    this._prover = d.id || rolle;
    this._planlegg(true);
    try {
      const svar = await this._hass.callWS(melding);
      const sek = (v) => (v == null ? null : `${String(v.toFixed(1)).replace(".", ",")} s`);
      const deler = [sek(svar.generering_s) && `talen tok ${sek(svar.generering_s)}`, sek(svar.start_s) && `høyttaleren startet etter ${sek(svar.start_s)}`].filter(Boolean);
      this._vis(deler.length ? `Spilt: ${deler.join(", ")}` : "Spilt");
    } catch (err) {
      this._vis(feiltekst(err), true);
    }
    this._prover = null;
    this._planlegg(true);
  }

  _stemmeBlokk(rolle) {
    const reserve = rolle === "reserve";
    const [mk, sk, vk] = reserve ? ["tts_reserve", "reserve_language", "reserve_voice"] : ["tts_platform", "language", "voice"];
    const motorId = this._verdi(mk) || "";
    const motor = this._motor(motorId);
    const motorer = this._tts.motorer || [];
    const endret = (k) => (k in this._utkast ? "endret" : "");

    const motorValg = [
      reserve ? `<option value="" ${!motorId ? "selected" : ""}>Ingen reserve</option>` : "",
      ...motorer.map((m) => `<option value="${esc(m.engine_id)}" ${motor?.engine_id === m.engine_id ? "selected" : ""}>${esc(motorNavn(m.engine_id))}</option>`),
      motorId && !motor ? `<option value="${esc(motorId)}" selected>${esc(motorId)}</option>` : "",
    ].join("");

    let sprakFelt = "";
    let stemmeFelt = "";
    let prove = "";
    if (motorId) {
      const sprak = this._verdi(sk) || "";
      const liste = this._sprakListe(motor);
      const visSprak = sprak || this._gjettSprak(motor);
      sprakFelt = `<div class="felt ${endret(sk)}"><label>Språk</label><select data-change="felt" data-key="${sk}">
        <option value="" ${!sprak ? "selected" : ""}>Standard${visSprak ? ` (${esc(this._sprakNavn(visSprak))})` : ""}</option>
        ${liste.map((l) => `<option value="${esc(l)}" ${l === sprak ? "selected" : ""}>${esc(this._sprakNavn(l))} · ${esc(l)}</option>`).join("")}
        ${sprak && !liste.includes(sprak) ? `<option value="${esc(sprak)}" selected>${esc(sprak)}</option>` : ""}
      </select></div>`;
      const stemme = this._verdi(vk) || "";
      const stemmer = motor ? this._stemmer(motor, visSprak) : [];
      const valg = (stemmer || []).map((v) => `<option value="${esc(v.id)}" ${v.id === stemme ? "selected" : ""}>${esc(v.navn)}</option>`).join("");
      stemmeFelt = `<div class="felt ${endret(vk)}"><label>Stemme</label><select data-change="lyd-stemme" data-key="${vk}" data-sprak="${sk}" data-lista="${esc(visSprak)}">
        <option value="" ${!stemme ? "selected" : ""}>${stemmer === null ? "Henter stemmer …" : "Standard"}</option>${valg}
        ${stemme && !(stemmer || []).some((v) => v.id === stemme) ? `<option value="${esc(stemme)}" selected>${esc(stemme)}</option>` : ""}
      </select></div>`;
      prove = `<button class="knapp" data-action="prov" data-rolle="${rolle}" ${this._prover ? "disabled" : ""}><ha-icon icon="mdi:play"></ha-icon>${this._prover === rolle ? "Spiller …" : "Prøv"}</button>`;
    }
    return `<div class="stemme-blokk">
      <div class="stemme-topp"><div><h3>${reserve ? "Reservestemme" : "Hovedstemme"}</h3>
        <div class="dempet liten">${reserve ? "Brukes for prioritetene du velger under, og når hovedstemmen ikke virker. Velg gjerne en lokal stemme som Piper." : "Brukes til alt annet."}</div></div>${prove}</div>
      <div class="skjema tre">
        <div class="felt ${endret(mk)}"><label>Motor</label><select data-change="lyd-motor" data-key="${mk}" data-sprak="${sk}" data-stemme="${vk}">${motorValg}</select></div>
        ${sprakFelt}${stemmeFelt}
      </div></div>`;
  }

  _lydSeksjon(s) {
    this._hentMotorer();
    const felt = Object.fromEntries(s.fields.map((f) => [f.key, f]));
    const endret = (k) => (k in this._utkast ? "endret" : "");
    const hoyttalere = this._provHoyttalere();
    const pa = this._provPa || hoyttalere[0]?.entity_id || "";
    const provPa = `<div class="prov-pa"><ha-icon icon="mdi:speaker"></ha-icon><span>Prøv på</span>
      <select data-change="prov-pa">${hoyttalere.map((h) => `<option value="${esc(h.entity_id)}" ${h.entity_id === pa ? "selected" : ""}>${esc(h.navn)}${h.omrade ? ` · ${esc(h.omrade)}` : ""}</option>`).join("")}</select>
      <span class="dempet liten">med testvolum</span></div>`;

    const harReserve = !!this._verdi("tts_reserve");
    const direkte = new Set(this._verdi("reserve_direkte") || []);
    const sek = Number(this._verdi("reserve_sekunder") ?? 8);
    const hovedNavn = motorNavn(this._verdi("tts_platform"));
    const reserveNavn = harReserve ? motorNavn(this._verdi("tts_reserve")) : "";
    const regler = harReserve
      ? `<div class="reserve-regler">
          <h3>Når hovedstemmen ikke virker</h3>
          <label class="hake stor-hake ${endret("reserve_ved_feil")}"><input type="checkbox" data-change="felt" data-key="reserve_ved_feil" ${this._verdi("reserve_ved_feil") ? "checked" : ""}>
            <span>Bruk ${esc(reserveNavn)} hvis ${esc(hovedNavn)} gir feil<div class="dempet liten">F.eks. uten internett, eller når tjenesten er nede.</div></span></label>
          <label class="hake stor-hake ${endret("reserve_sekunder")}"><input type="checkbox" data-change="reserve-treg" ${sek > 0 ? "checked" : ""}>
            <span>Bruk ${esc(reserveNavn)} hvis ${esc(hovedNavn)} bruker mer enn
              <input class="smal" type="number" min="1" max="30" step="1" value="${esc(sek > 0 ? sek : 8)}" data-change="felt" data-key="reserve_sekunder" ${sek > 0 ? "" : "disabled"}> sekunder
              <div class="dempet liten">Edge bruker ofte noen sekunder første gang en tekst leses. Uten haken venter vi så lenge det tar.</div></span></label>
          <p class="dempet liten">Er ingen av disse på og ${esc(hovedNavn)} feiler, blir det ingen lyd for den meldingen. Push sendes som vanlig.</p>
        </div>`
      : `<p class="dempet liten">Velg en reservestemme, f.eks. Piper som går lokalt i Home Assistant. Da kan du gi alarmer sin egen stemme under «Per prioritet», og meldinger spilles selv om Microsoft er treg eller nettet er nede.</p>`;

    const stemmeValg = (p) => {
      if (!harReserve) return `<span class="dempet liten">${esc(hovedNavn)}</span>`;
      const reserve = direkte.has(p);
      return `<select data-change="stemme-prio" data-prio="${p}">
        <option value="hoved" ${!reserve ? "selected" : ""}>${esc(hovedNavn)}</option>
        <option value="reserve" ${reserve ? "selected" : ""}>${esc(reserveNavn)}</option></select>`;
    };

    const chimeValg = (k) => {
      const v = this._verdi(k) ?? "";
      const liste = felt[k]?.options || [];
      return `<select data-change="felt" data-key="${k}">
        <option value="" ${!v ? "selected" : ""}>Ingen lyd</option>
        ${liste.map((o) => `<option value="${esc(o)}" ${o === v ? "selected" : ""}>${esc(lydNavn(o))}</option>`).join("")}
        ${v && !liste.includes(v) ? `<option value="${esc(v)}" selected>${esc(v)}</option>` : ""}</select>`;
    };
    const rader = PRIO_REKKE.map((p) => {
      const ck = `chime_${p}`, tk = `tempo_${p}`;
      return `<tr>
        <td><span class="chip ${PRIO[p].klasse}">${PRIO[p].navn}</span></td>
        <td class="${endret("reserve_direkte")}">${stemmeValg(p)}</td>
        <td class="${endret(ck)}">${chimeValg(ck)}</td>
        <td class="${endret(tk)}"><div class="tall"><input class="smal" type="number" min="50" max="200" step="5" value="${esc(this._verdi(tk) ?? "")}" data-change="felt" data-key="${tk}"><span>%</span></div></td>
        <td><button class="knapp" data-action="prov" data-prioritet="${p}" data-id="p-${p}" ${this._prover ? "disabled" : ""}><ha-icon icon="mdi:play"></ha-icon>${this._prover === `p-${p}` ? "Spiller …" : "Prøv"}</button></td>
      </tr>`;
    }).join("");
    const prioTabell = `<h3>Per prioritet</h3>
      <p class="dempet liten">Her bestemmer du hvilken stemme som leser info, advarsel og alarm. Gi f.eks. alarm den lokale stemmen, så starter den raskt og virker uten nett.</p>
      <div class="tabell-rull"><table class="stat-tabell lyd-tabell"><thead><tr><th></th><th>Stemme</th><th>Lyd før</th><th>Tempo</th><th></th></tr></thead><tbody>${rader}
      <tr><td class="dempet liten">Etter alarm</td><td></td><td class="${endret("chime_alarm_slutt")}">${chimeValg("chime_alarm_slutt")}</td><td></td><td></td></tr></tbody></table></div>`;

    const mer = ["ekstra_spill", "tale_maks", "advarsel_spill", "tts_pitch", "pause_for", "senk_musikk"].filter((k) => felt[k]).map((k) => this._felt(felt[k])).join("");
    return `<section class="kort"><header><ha-icon icon="mdi:account-voice"></ha-icon><h2>Lyd og stemme</h2></header>
      ${provPa}
      ${this._stemmeBlokk("hoved")}
      ${this._stemmeBlokk("reserve")}
      ${regler}
      ${prioTabell}
      <h3>Mer</h3><div class="skjema">${mer}</div>
      ${this._lagreKnapper("lyd")}
      <p class="dempet liten">Prøv bruker det som står i skjemaet, også før du lagrer. Lyd og stemme lagres uten at integrasjonen starter på nytt.</p></section>`;
  }

  _felt(f) {
    const v = this._verdi(f.key);
    const endret = f.key in this._utkast ? "endret" : "";
    const hjelp = f.help ? `<div class="dempet liten">${esc(f.help)}</div>` : "";
    let kontroll = "";
    switch (f.type) {
      case "number":
        kontroll = `<div class="tall"><input type="number" min="${f.min ?? ""}" max="${f.max ?? ""}" step="${f.step ?? "any"}" value="${esc(v ?? "")}" data-change="felt" data-key="${f.key}"><span>${esc(f.unit || "")}</span></div>`;
        break;
      case "select":
        kontroll = `<select data-change="felt" data-key="${f.key}">${f.options
          .map((o) => `<option value="${esc(o)}" ${o === v ? "selected" : ""}>${esc(f.labels?.[o] || o)}</option>`)
          .join("")}</select>`;
        break;
      case "multi": {
        const valgte = new Set(v || []);
        kontroll = `<div class="chips">${f.options
          .map((o) => `<button class="chip knapp-chip ${valgte.has(o) ? "pa" : ""}" data-action="multi" data-key="${f.key}" data-value="${esc(o)}">${esc(f.labels?.[o] || o)}</button>`)
          .join("")}</div>`;
        break;
      }
      case "entity":
      case "entities":
        kontroll = this._entitetVelger(f, v);
        break;
      case "textarea":
        kontroll = `<textarea rows="4" data-change="felt" data-key="${f.key}">${esc(v ?? "")}</textarea>`;
        break;
      case "boolean":
        return `<div class="felt ${endret}"><label class="hake stor-hake"><input type="checkbox" data-change="felt" data-key="${f.key}" ${v ? "checked" : ""}><span>${esc(f.label)}</span></label>${hjelp}</div>`;
      default:
        kontroll = `<input type="text" value="${esc(v ?? "")}" data-change="felt" data-key="${f.key}">`;
    }
    return `<div class="felt ${endret}"><label>${esc(f.label)}</label>${kontroll}${hjelp}</div>`;
  }

  _entitetNavn(id) {
    return this._hass.states[id]?.attributes?.friendly_name || id;
  }

  _entitetRom(id) {
    const h = this._hass;
    const e = h.entities?.[id];
    const omrade = e?.area_id || (e?.device_id && h.devices?.[e.device_id]?.area_id);
    return omrade ? h.areas?.[omrade]?.name || "" : "";
  }

  _entitetTilstand(id) {
    const st = this._hass.states[id];
    if (!st) return "finnes ikke";
    const enhet = st.attributes?.unit_of_measurement;
    const tekst = { on: "på", off: "av", unavailable: "utilgjengelig", unknown: "ukjent" }[st.state] ?? st.state;
    return enhet ? `${tekst} ${enhet}` : tekst;
  }

  _sokEntiteter(f, sok, utenom) {
    const domener = f.domain || [];
    const ord = sok.toLowerCase().split(/\s+/).filter(Boolean);
    const treff = [];
    for (const id of Object.keys(this._hass.states)) {
      if (domener.length && !domener.includes(id.split(".")[0])) continue;
      if (utenom.includes(id) || (f.exclude || []).includes(id)) continue;
      const navn = this._entitetNavn(id);
      const rom = this._entitetRom(id);
      const tekst = `${navn} ${id} ${rom}`.toLowerCase();
      if (!ord.every((o) => tekst.includes(o))) continue;
      // Navn som starter med søket kommer først.
      const forst = navn.toLowerCase().startsWith(ord[0] || "") ? 0 : 1;
      treff.push({ id, navn, rom, forst });
    }
    treff.sort((a, b) => a.forst - b.forst || a.navn.localeCompare(b.navn, "nb"));
    return treff;
  }

  _entitetVelger(f, v, utenChips = false) {
    const valgte = f.type === "entity" ? (v ? [v] : []) : v || [];
    const chips = valgte
      .map((id) => {
        const rom = this._entitetRom(id);
        return `<span class="chip valgt-entitet" title="${esc(id)}"><span><b>${esc(this._entitetNavn(id))}</b>
          <small>${esc([rom, this._entitetTilstand(id)].filter(Boolean).join(" · "))}</small></span>
          <button class="ikon-knapp liten-knapp" data-action="fjern-entitet" data-key="${f.key}" data-entity="${esc(id)}" title="Fjern"><ha-icon icon="mdi:close"></ha-icon></button></span>`;
      })
      .join("");
    const sok = this._entSok?.[f.key] || "";
    let resultat = "";
    if (sok.trim()) {
      const treff = this._sokEntiteter(f, sok, valgte);
      const vis = treff.slice(0, 25);
      resultat = `<ul class="entitet-treff">${
        vis
          .map(
            (t) => `<li data-action="velg-entitet" data-key="${f.key}" data-entity="${esc(t.id)}">
              <div><b>${esc(t.navn)}</b><div class="dempet liten">${esc(t.id)}${t.rom ? ` · ${esc(t.rom)}` : ""}</div></div>
              <span class="dempet liten">${esc(this._entitetTilstand(t.id))}</span></li>`,
          )
          .join("") || `<li class="dempet tom">Ingen treff på «${esc(sok)}»</li>`
      }${treff.length > vis.length ? `<li class="dempet tom">${treff.length - vis.length} til – skriv mer for å snevre inn</li>` : ""}</ul>`;
    }
    const plassholder = f.type === "entity" && valgte.length ? "Søk for å bytte …" : "Søk etter navn, rom eller id …";
    const valgtListe = utenChips ? "" : `<div class="chips">${chips || `<span class="dempet liten">Ingen valgt</span>`}</div>`;
    return `${valgtListe}
      <div class="entitet-sok"><ha-icon icon="mdi:magnify"></ha-icon>
        <input type="search" placeholder="${plassholder}" value="${esc(sok)}" data-input="entitet-sok" data-key="${f.key}" autocomplete="off"></div>
      ${resultat}`;
  }
}

// ---------------------------------------------------------------- oppdater DOM uten å miste fokus

function morph(fra, til) {
  const gamle = Array.from(fra.childNodes);
  const nye = Array.from(til.childNodes);
  nye.forEach((n, i) => {
    const o = gamle[i];
    if (!o) fra.appendChild(n);
    else if (o.nodeType !== n.nodeType || o.nodeName !== n.nodeName) fra.replaceChild(n, o);
    else if (o.nodeType === 1) morphElement(o, n);
    else if (o.nodeValue !== n.nodeValue) o.nodeValue = n.nodeValue;
  });
  for (let i = nye.length; i < gamle.length; i++) gamle[i].remove();
}

function morphElement(o, n) {
  const egen = o.tagName.includes("-");
  if (!egen) for (const { name } of Array.from(o.attributes)) if (!n.hasAttribute(name)) o.removeAttribute(name);
  for (const { name, value } of Array.from(n.attributes)) if (o.getAttribute(name) !== value) o.setAttribute(name, value);
  if (egen) return;
  const fokus = o.getRootNode().activeElement === o;
  if (o.tagName === "INPUT") {
    if (o.type === "checkbox" || o.type === "radio") {
      const pa = n.hasAttribute("checked");
      if (o.checked !== pa) o.checked = pa;
      return;
    }
    const verdi = n.getAttribute("value") ?? "";
    if (!fokus && o.value !== verdi) o.value = verdi;
    return;
  }
  if (o.tagName === "TEXTAREA") {
    if (!fokus && o.value !== n.value) o.value = n.value;
    return;
  }
  let valgt = null;
  if (o.tagName === "SELECT") {
    const opt = Array.from(n.children).find((c) => c.hasAttribute("selected")) || n.children[0];
    valgt = opt ? opt.getAttribute("value") ?? opt.textContent : null;
  }
  morph(o, n);
  if (valgt !== null && !fokus && o.value !== valgt) o.value = valgt;
}

// ---------------------------------------------------------------- utseende

const CSS = `
:host {
  display: block; min-height: 100vh;
  background: var(--primary-background-color);
  color: var(--primary-text-color);
  font-family: var(--ha-font-family-body, var(--paper-font-body1_-_font-family, system-ui, sans-serif));
  --ts-ok: var(--success-color, #43a047);
  --ts-info: var(--info-color, #2f95e8);
  --ts-warn: var(--warning-color, #f4a100);
  --ts-bad: var(--error-color, #db4437);
  --ts-kort: var(--card-background-color, var(--ha-card-background, #fff));
  --ts-linje: var(--divider-color, rgba(127,127,127,.2));
  --ts-dempet: var(--secondary-text-color, #727272);
  --ts-radius: var(--ha-card-border-radius, 12px);
}
* { box-sizing: border-box; }
.toolbar {
  position: sticky; top: 0; z-index: 3; display: flex; align-items: center; gap: 8px;
  height: var(--header-height, 56px); padding: 0 8px 0 4px;
  background: var(--app-header-background-color, var(--primary-background-color));
  color: var(--app-header-text-color, var(--primary-text-color));
  border-bottom: var(--app-header-border-bottom, 1px solid var(--ts-linje));
}
.tittel { font-size: 20px; font-weight: 400; margin-left: 4px; }
.toolbar .chips { margin-left: auto; }
.faner {
  position: sticky; top: var(--header-height, 56px); z-index: 2; display: flex; gap: 4px;
  padding: 6px 12px; overflow-x: auto; background: var(--primary-background-color);
  border-bottom: 1px solid var(--ts-linje);
}
.fane {
  display: inline-flex; align-items: center; gap: 6px; padding: 8px 14px; border-radius: 999px;
  border: 0; background: none; color: var(--ts-dempet); font: inherit; font-size: 14px; cursor: pointer; white-space: nowrap;
  --mdc-icon-size: 18px;
}
.fane.aktiv { background: color-mix(in srgb, var(--primary-color) 14%, transparent); color: var(--primary-color); font-weight: 500; }
.innhold { max-width: 980px; margin: 0 auto; padding: 12px 12px 96px; display: flex; flex-direction: column; gap: 12px; }
.kort { background: var(--ts-kort); border-radius: var(--ts-radius); padding: 14px 16px; border: 1px solid var(--ts-linje); box-shadow: var(--ha-card-box-shadow, none); }
.kort header { display: flex; align-items: center; gap: 10px; margin-bottom: 6px; flex-wrap: wrap; --mdc-icon-size: 20px; }
.kort header > ha-icon { color: var(--primary-color); }
h2 { font-size: 16px; font-weight: 500; margin: 0; }
.kort.alarm { border-color: color-mix(in srgb, var(--ts-bad) 55%, transparent); background: color-mix(in srgb, var(--ts-bad) 9%, var(--ts-kort)); }
.kort.alarm header > ha-icon { color: var(--ts-bad); }
.kort.feil { color: var(--ts-bad); }
.kom-i-gang { border-color: var(--primary-color); }
.testkort { border-color: var(--primary-color); }
.advarsel-kort { border-color: color-mix(in srgb, var(--ts-warn) 60%, transparent); background: color-mix(in srgb, var(--ts-warn) 8%, var(--ts-kort)); }
.advarsel-kort header > ha-icon { color: var(--ts-warn); }
.advarsler { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.advarsler li { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 14px; }
.advarsler li span { flex: 1; min-width: 200px; overflow-wrap: anywhere; }
.liste li.omrade.advarsel { color: var(--ts-warn); }
.liste li.borte-rad .navn b { text-decoration: line-through; color: var(--ts-dempet); }
.kom-i-gang ol { margin: 4px 0 0; padding-left: 20px; display: flex; flex-direction: column; gap: 10px; }
.kom-i-gang li { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.kom-i-gang li b { margin-right: 2px; }
.kom-i-gang li .knapp { margin-left: auto; }
.laster { padding: 40px; text-align: center; color: var(--ts-dempet); }
.mellom { flex: 1; }
.stor { font-size: 18px; font-weight: 500; }
.dempet { color: var(--ts-dempet); }
.liten { font-size: 12px; }
.midt { text-align: center; }
p { margin: 4px 0 8px; }
.ok { color: var(--ts-ok); display: inline-flex; align-items: center; gap: 4px; --mdc-icon-size: 16px; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.chip {
  display: inline-flex; align-items: center; gap: 4px; padding: 3px 10px; border-radius: 999px; font-size: 13px;
  background: color-mix(in srgb, var(--primary-text-color) 7%, transparent); --mdc-icon-size: 16px;
}
.chip.bad { background: var(--ts-bad); color: #fff; }
.knapp-chip, .chip.knapp-chip.bad { border: 1px solid var(--ts-linje); cursor: pointer; font: inherit; font-size: 13px; color: inherit; background: none; }
.knapp-chip.pa { background: color-mix(in srgb, var(--primary-color) 16%, transparent); border-color: var(--primary-color); }
.knapp-chip.info.pa { background: color-mix(in srgb, var(--ts-info) 18%, transparent); border-color: var(--ts-info); }
.knapp-chip.warn.pa { background: color-mix(in srgb, var(--ts-warn) 20%, transparent); border-color: var(--ts-warn); }
.knapp-chip.bad.pa { background: color-mix(in srgb, var(--ts-bad) 18%, transparent); border-color: var(--ts-bad); }
.knapp {
  display: inline-flex; align-items: center; gap: 6px; padding: 7px 14px; border-radius: 8px; cursor: pointer;
  border: 1px solid var(--ts-linje); background: none; color: var(--primary-text-color); font: inherit; font-size: 14px;
  --mdc-icon-size: 18px;
}
.knapp.primar { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
.knapp:disabled { opacity: .5; cursor: default; }
.ikon-knapp { border: 0; background: none; color: inherit; cursor: pointer; padding: 8px; border-radius: 50%; display: inline-flex; --mdc-icon-size: 22px; }
.ikon-knapp.liten-knapp { padding: 0 0 0 4px; --mdc-icon-size: 14px; }
.status { display: flex; flex-direction: column; gap: 4px; margin: 4px 0 12px; font-size: 14px; }
.status div { display: flex; align-items: center; gap: 6px; --mdc-icon-size: 16px; }
.brytere { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 8px; }
.bryter {
  display: flex; align-items: center; gap: 10px; padding: 12px; border-radius: 10px; cursor: pointer;
  border: 1px solid var(--ts-linje); background: none; color: inherit; font: inherit; text-align: left; --mdc-icon-size: 22px;
}
.bryter span { flex: 1; display: flex; flex-direction: column; }
.bryter small { font-size: 11px; color: var(--ts-dempet); }
.bryter b { font-size: 12px; color: var(--ts-dempet); font-weight: 500; }
.bryter.pa { background: color-mix(in srgb, var(--primary-color) 13%, transparent); border-color: var(--primary-color); }
.bryter.pa ha-icon, .bryter.pa b { color: var(--primary-color); }
.liste { list-style: none; margin: 0; padding: 0; }
.liste li { display: flex; align-items: center; gap: 10px; padding: 9px 0; border-bottom: 1px solid var(--ts-linje); }
.liste li:last-child { border-bottom: 0; }
.liste .navn { flex: 1; min-width: 0; cursor: pointer; }
.liste .hoyre { display: flex; align-items: center; gap: 10px; font-size: 13px; text-align: right; }
.liste li.omrade { font-size: 12px; text-transform: uppercase; letter-spacing: .04em; color: var(--ts-dempet); padding: 14px 0 4px; border-bottom: 0; }
.liste li.borte { opacity: .55; }
.liste li.valgt .navn b { color: var(--primary-color); }
.merke { font-size: 11px; padding: 1px 7px; border-radius: 999px; margin-left: 6px; background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); font-weight: 400; }
.alarmer { list-style: none; margin: 0; padding: 0; }
/* Alarmlista: blinker = aktiv og ikke kvittert, lyseblå = gått over, fast = kvittert og aktiv. */
.al-liste { list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.al-rad { --al: var(--ts-bad); display: flex; align-items: center; gap: 12px; padding: 10px 12px; border-radius: 10px; border: 1px solid var(--ts-linje); border-left: 6px solid var(--al); }
.al-rad.warn { --al: var(--ts-warn); }
.al-rad.normal { --al: #64b5f6; background: color-mix(in srgb, #64b5f6 18%, var(--ts-kort)); border-color: color-mix(in srgb, #64b5f6 55%, transparent); border-left-color: #64b5f6; }
.al-rad.kvittert { background: color-mix(in srgb, var(--al) 16%, var(--ts-kort)); border-color: color-mix(in srgb, var(--al) 50%, transparent); border-left-color: var(--al); }
.al-rad.ny { animation: al-blink 1s steps(1, end) infinite; border-color: var(--al); }
.al-tekst { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.al-lampe { width: 14px; height: 14px; border-radius: 50%; flex: none; background: var(--al); }
.al-rad.ny .al-lampe { box-shadow: 0 0 8px var(--al); }
@keyframes al-blink { 0% { background: color-mix(in srgb, var(--al) 32%, var(--ts-kort)); } 50% { background: var(--ts-kort); } }
.al-teller { display: inline-flex; align-items: center; justify-content: center; min-width: 18px; height: 18px; padding: 0 5px; border-radius: 9px; font-size: 11px; font-weight: 600; color: #fff; background: #64b5f6; margin-left: 2px; }
.al-teller.ny { --al: var(--ts-bad); background: var(--al); animation: al-blink-teller 1s steps(1, end) infinite; }
.al-teller.ny.warn { --al: var(--ts-warn); }
@keyframes al-blink-teller { 50% { opacity: .35; } }
.al-alle { margin-left: auto; }
.al-hist { cursor: pointer; --al: var(--ts-bad); }
.al-hist.warn { --al: var(--ts-warn); }
.al-hist .al-lampe { display: inline-block; width: 10px; height: 10px; }
.al-hist-detaljer ul { margin: 0; padding: 4px 0 8px 18px; font-size: 13px; color: var(--ts-dempet); }
.nowrap { white-space: nowrap; }
.al-forklaring .al-rad { padding: 8px 12px; }
@media (prefers-reduced-motion: reduce) {
  .al-rad.ny, .al-teller.ny { animation: none; }
  .al-rad.ny { background: color-mix(in srgb, var(--al) 32%, var(--ts-kort)); border-width: 2px; border-left-width: 6px; }
}
.alarmer li { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 8px 0; flex-wrap: wrap; }
.knapper { display: flex; gap: 8px; }
.volum { display: grid; grid-template-columns: 170px 1fr 54px; align-items: center; gap: 10px; padding: 4px 0; font-size: 14px; }
.volum input {
  -webkit-appearance: none; appearance: none; width: 100%; height: 6px; margin: 8px 0; border-radius: 3px; cursor: pointer;
  background:
    linear-gradient(to right, var(--primary-color) 0 var(--v, 0%), var(--ts-linje) var(--v, 0%) var(--maks, 100%), transparent var(--maks, 100%)),
    linear-gradient(to right, transparent calc(var(--maks, 100%) - 1px), var(--strek, transparent) calc(var(--maks, 100%) - 1px) calc(var(--maks, 100%) + 1px), transparent calc(var(--maks, 100%) + 1px)),
    linear-gradient(to right, var(--card-background-color, #fff) 0 var(--maks, 100%), transparent var(--maks, 100%)),
    repeating-linear-gradient(135deg, color-mix(in srgb, var(--primary-text-color) 22%, transparent) 0 2px, transparent 2px 5px);
  box-shadow: inset 0 0 0 1px var(--ts-linje);
}
.volum input::-moz-range-track { background: transparent; }
.volum input::-webkit-slider-thumb { -webkit-appearance: none; width: 18px; height: 18px; border-radius: 50%; background: var(--primary-color); border: 2px solid var(--card-background-color, #fff); box-shadow: 0 0 0 1px var(--ts-linje); }
.volum input::-moz-range-thumb { width: 14px; height: 14px; border-radius: 50%; background: var(--primary-color); border: 2px solid var(--card-background-color, #fff); }
.volum .verdi { display: flex; flex-direction: column; line-height: 1.2; }
.volum .maks-tekst { font-size: 11px; color: var(--ts-warn); }
.volum label small { font-size: 12px; }
.volum-gruppe + .volum-gruppe { border-top: 1px solid var(--ts-linje); margin-top: 4px; padding-top: 4px; }
.volum-tak { margin: 0 0 4px 6px; padding-left: 12px; border-left: 2px solid var(--ts-linje); }
.volum-tak .volum label { color: var(--ts-dempet); font-size: 13px; }
.verdi { text-align: right; font-variant-numeric: tabular-nums; }
.regel { padding: 10px 0; border-bottom: 1px solid var(--ts-linje); }
.regel:last-child { border-bottom: 0; }
.regel-topp { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 6px; }
.status { font-size: 12px; padding: 2px 8px; border-radius: 999px; }
.status.ok { color: var(--ts-ok); background: color-mix(in srgb, var(--ts-ok) 12%, transparent); }
.status.av { color: var(--ts-dempet); background: color-mix(in srgb, var(--primary-text-color) 7%, transparent); }
.dognlinje { position: relative; height: 12px; border-radius: 6px; background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); overflow: hidden; }
.dognlinje .del { position: absolute; top: 0; bottom: 0; background: var(--ts-ok); opacity: .8; }
.dognlinje .del.natt { background: color-mix(in srgb, var(--ts-ok) 45%, transparent); opacity: 1; }
.dognlinje.sperret .del { background: repeating-linear-gradient(45deg, var(--ts-dempet) 0 4px, transparent 4px 8px); opacity: .5; }
.dognlinje .na { position: absolute; top: -2px; bottom: -2px; width: 2px; background: var(--primary-text-color); }
.dagdel { margin-top: -12px; position: relative; }
.dagdel .dognlinje { background: transparent; }
.dagdel .na { display: none; }
.skala { display: flex; justify-content: space-between; font-size: 11px; color: var(--ts-dempet); margin: 8px 0 2px; }
.regel-tid { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; font-size: 14px; margin-top: 8px; }
.regel-tid input[type=time] { padding: 4px 8px; }
.regel-tekst { font-size: 12px; color: var(--ts-dempet); margin-top: 4px; }
.tider { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
.tid { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--ts-dempet); }
input[type=time], input[type=text], input[type=number], input[type=search], select, textarea {
  font: inherit; font-size: 14px; padding: 8px 10px; border-radius: 8px; border: 1px solid var(--ts-linje);
  background: var(--ts-kort); color: var(--primary-text-color);
}
textarea { width: 100%; resize: vertical; }
.send-rad { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-top: 8px; }
.hake { display: inline-flex; align-items: center; gap: 4px; font-size: 13px; cursor: pointer; }
.stor-hake { flex: 1; align-items: flex-start; gap: 10px; font-size: 14px; }
.stor-hake input { margin-top: 3px; }
.prikk { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 6px; background: var(--ts-info); }
.prikk.warn { background: var(--ts-warn); } .prikk.bad { background: var(--ts-bad); }
.liste li > div:first-child { flex: 1; }
.vippe { position: relative; display: inline-block; width: 36px; height: 20px; flex: none; }
.vippe input { opacity: 0; width: 0; height: 0; }
.vippe span { position: absolute; inset: 0; border-radius: 20px; background: var(--ts-linje); transition: .15s; cursor: pointer; }
.vippe span::before { content: ""; position: absolute; width: 14px; height: 14px; left: 3px; top: 3px; border-radius: 50%; background: #fff; transition: .15s; }
.vippe input:checked + span { background: var(--primary-color); }
.vippe input:checked + span::before { transform: translateX(16px); }
.vippe.blokkert input:checked + span { background: var(--disabled-text-color, #9e9e9e); }
.vippe.blokkert span::after { content: ""; position: absolute; left: 6px; top: 6px; width: 2px; height: 8px; border-left: 2px solid #fff; border-right: 2px solid #fff; box-sizing: content-box; }
.chip.regel { background: color-mix(in srgb, var(--ts-warn) 22%, transparent); font-size: 12px; padding: 2px 8px; white-space: nowrap; }
.kort.info-del { padding: 0; }
.chip.info { background: color-mix(in srgb, var(--ts-info) 18%, transparent); }
.chip.warn { background: color-mix(in srgb, var(--ts-warn) 22%, transparent); }
.info-topp { display: flex; align-items: center; gap: 10px; width: 100%; padding: 14px 16px; background: none; border: 0; color: inherit; font: inherit; cursor: pointer; text-align: left; --mdc-icon-size: 20px; }
.info-topp > ha-icon:first-child { color: var(--primary-color); }
.info-topp .pil { color: var(--ts-dempet); }
.info-innhold { padding: 0 16px 14px; font-size: 14px; line-height: 1.5; }
.info-innhold h3 { font-size: 14px; font-weight: 500; margin: 14px 0 4px; }
.info-innhold p { margin: 6px 0; }
.trinn, .punkter { margin: 4px 0 8px; padding-left: 20px; }
.trinn li, .punkter li { margin: 4px 0; }
code { font-family: var(--code-font-family, ui-monospace, monospace); font-size: 12.5px; background: color-mix(in srgb, var(--primary-text-color) 7%, transparent); padding: 1px 4px; border-radius: 4px; }
.kode { position: relative; margin: 6px 0 10px; }
.kode pre { margin: 0; padding: 10px 40px 10px 12px; overflow-x: auto; font-family: var(--code-font-family, ui-monospace, monospace); font-size: 12.5px; line-height: 1.45; background: color-mix(in srgb, var(--primary-text-color) 6%, transparent); border: 1px solid var(--ts-linje); border-radius: 8px; }
.kode .kopier { position: absolute; top: 4px; right: 4px; }
.info-tabell { width: 100%; border-collapse: collapse; font-size: 13px; margin: 4px 0 8px; }
.info-tabell th, .info-tabell td { text-align: left; padding: 6px 8px 6px 0; border-bottom: 1px solid var(--ts-linje); vertical-align: top; }
.info-tabell th { font-weight: 500; color: var(--ts-dempet); }
li.klikkbar { cursor: pointer; }
li.klikkbar:hover { background: color-mix(in srgb, var(--primary-color) 6%, transparent); }
.stat-topp { display: flex; align-items: center; gap: 8px 16px; flex-wrap: wrap; }
.stat-brikker { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; }
.stat-brikke { background: var(--ts-kort); border: 1px solid var(--ts-linje); border-radius: var(--ts-radius); padding: 12px 14px; }
.stat-brikke.advar { border-color: color-mix(in srgb, var(--ts-warn) 60%, transparent); }
.stat-tall { font-size: 26px; font-weight: 500; margin: 2px 0; font-variant-numeric: tabular-nums; }
.stat-svg { width: 100%; height: auto; display: block; overflow: visible; }
.stat-svg .akse { font-size: 11px; fill: var(--ts-dempet); }
.stat-svg .rutenett { stroke: var(--ts-linje); stroke-width: 1; vector-effect: non-scaling-stroke; }
.stat-svg .treff { fill: transparent; }
.stat-svg .treff:hover { fill: color-mix(in srgb, var(--primary-text-color) 6%, transparent); }
.stat-forklaring { display: flex; gap: 14px; font-size: 12px; color: var(--ts-dempet); margin: 2px 0 8px; }
.stat-forklaring i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 5px; vertical-align: -1px; }
.tabell-rull { overflow-x: auto; }
.ev-liste li > ha-icon { flex: none; color: var(--ts-warn); }
.ev-liste li > ha-icon.bad-ikon { color: var(--ts-bad); }
.ev-liste .hoyre { flex-wrap: wrap; justify-content: flex-end; margin-left: auto; }
.ev-kat { display: flex; gap: 10px; align-items: flex-start; min-width: 220px; }
.ev-kat ha-icon { color: var(--primary-color); flex: none; }
.ev-tabell select { max-width: 190px; }
.ev-tid { width: 120px; min-width: 120px; }
header.sammenlegg { cursor: pointer; user-select: none; }
.kun-lese-info { display: flex; gap: 10px; align-items: center; color: var(--secondary-text-color); }
.las-knapp { --mdc-icon-size: 18px; }
.las-knapp.apen { color: var(--ts-warn); border-color: color-mix(in srgb, var(--ts-warn) 60%, transparent); }
.volum-last .volum input[type="range"] { opacity: 0.55; cursor: not-allowed; }
header.sammenlegg > .pil { margin-left: auto; color: var(--secondary-text-color); flex: none; }
header.sammenlegg > .mellom ~ .pil { margin-left: 0; }
.kort.lukket > :not(header) { display: none; }
.kort.lukket > header { margin-bottom: 0; }
.ev-filter { margin: 4px 0 8px; }
.ev-filter input[type="search"] { flex: 1; min-width: 180px; }
.ev-rom { display: flex; align-items: center; gap: 10px; margin: 14px 0 2px; }
.ev-rom h3 { margin: 0; font-size: 1rem; }
.ev-rom .liten-knapp { margin-left: auto; padding: 2px 10px; font-size: 0.85rem; }
.ev-liste li { flex-wrap: wrap; }
.ev-liste li .hoyre .knapp ha-icon { --mdc-icon-size: 16px; }
.ev-meny { flex-basis: 100%; display: flex; flex-wrap: wrap; gap: 6px; align-items: center; padding: 8px 0 2px 34px; }
.ev-kort { display: grid; gap: 10px; }
.ev-kat-kort { border: 1px solid var(--divider-color, #e0e0e0); border-radius: 10px; padding: 10px; display: grid; gap: 8px; }
.ev-kat-kort label { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
.ev-kat-kort select { max-width: 60%; }
.advar-tekst { color: var(--ts-warn); }
.ev-send { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.stat-tabell { width: 100%; border-collapse: collapse; font-size: 13px; }
.stat-tabell th { text-align: left; font-weight: 500; color: var(--ts-dempet); padding: 6px 8px 6px 0; border-bottom: 1px solid var(--ts-linje); white-space: nowrap; }
.stat-tabell td { padding: 7px 8px 7px 0; border-bottom: 1px solid var(--ts-linje); vertical-align: middle; }
.stat-tabell tr:last-child td { border-bottom: 0; }
.tall-kol { text-align: right !important; font-variant-numeric: tabular-nums; white-space: nowrap; }
.stolpe-kol { width: 30%; min-width: 90px; }
.stolpe { position: relative; height: 10px; border-radius: 4px; background: color-mix(in srgb, var(--primary-text-color) 5%, transparent); }
.stolpe span { position: absolute; left: 0; top: 0; bottom: 0; border-radius: 4px; }
.stolpe .p90 { background: color-mix(in srgb, var(--primary-color) 28%, transparent); }
.stolpe .med { background: var(--primary-color); }
.advar-tekst { color: var(--ts-warn); --mdc-icon-size: 15px; }
.chip.advar, .chip.liten-chip.advar { background: color-mix(in srgb, var(--ts-warn) 22%, transparent); }
.liten-chip { font-size: 11.5px; padding: 1px 8px; }
.siste-rad .navn { display: flex; flex-direction: column; gap: 4px; }
.liten-knapp-tekst { font-size: 12px; padding: 3px 10px; margin-left: 6px; }
.prov-pa { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin: 4px 0 10px; --mdc-icon-size: 18px; }
.prov-pa select { max-width: 260px; }
.stemme-blokk { border: 1px solid var(--ts-linje); border-radius: 10px; padding: 10px 12px; margin: 8px 0; }
.stemme-topp { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.stemme-topp h3, .kort h3 { font-size: 14px; font-weight: 500; margin: 12px 0 6px; }
.stemme-topp h3 { margin: 2px 0; }
.skjema.tre { display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); }
.reserve-regler { display: flex; flex-direction: column; gap: 10px; margin: 6px 0 4px; padding-left: 2px; }
.reserve-regler h3 { margin-bottom: 0; }
.reserve-regler input.smal { margin: 0 4px; }
.reserve-regler .hake { flex-wrap: wrap; align-items: center; gap: 6px; }
input.smal { width: 72px; }
.lyd-tabell td { padding-right: 10px; }
.lyd-tabell select { min-width: 140px; }
td.endret select, td.endret input { outline: 2px solid color-mix(in srgb, var(--primary-color) 45%, transparent); outline-offset: 1px; border-radius: 4px; }
.hake.endret > span:first-child, .hake.endret > input + span { color: var(--primary-color); }
.kolonner { position: relative; display: flex; align-items: stretch; gap: 2px; height: 150px; padding-top: 16px; border-bottom: 1px solid var(--ts-linje); margin-bottom: 20px; }
.kolonner.lav { height: 90px; }
.kolonner .y-maks { position: absolute; top: 0; left: 0; font-size: 11px; color: var(--ts-dempet); }
.kolonner .kol { flex: 1; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; position: relative; min-width: 0; }
.kolonner .kol:hover { background: color-mix(in srgb, var(--primary-text-color) 5%, transparent); border-radius: 4px 4px 0 0; }
.kolonner .stabel { width: min(24px, 80%); height: 100%; display: flex; flex-direction: column; justify-content: flex-end; gap: 2px; }
.kolonner .stabel span { display: block; width: 100%; min-height: 2px; }
.kolonner .stabel span:first-child { border-radius: 4px 4px 0 0; }
.kolonner .kol-etikett { position: absolute; bottom: -18px; font-size: 11px; color: var(--ts-dempet); white-space: nowrap; }
.forklaring { display: grid; grid-template-columns: max-content 1fr; gap: 4px 12px; font-size: 13px; margin: 4px 0 12px; }
.forklaring dt { font-weight: 500; } .forklaring dd { margin: 0; color: var(--ts-dempet); }
.sok-rad { display: flex; gap: 10px; align-items: center; margin: 12px 0 4px; }
.sok-rad input { flex: 1; }
.rolle-valg select { min-width: 130px; }
.info-volum input { width: 4.2em; padding: 4px 6px; border: 1px solid var(--divider-color); border-radius: 6px; background: var(--card-background-color); color: var(--primary-text-color); font: inherit; }
.info-volum input::placeholder { color: var(--secondary-text-color); opacity: .7; }
.lagre-linje {
  position: sticky; bottom: 12px; display: flex; align-items: center; gap: 10px; padding: 10px 14px; border-radius: var(--ts-radius);
  background: var(--ts-kort); border: 1px solid var(--primary-color); box-shadow: 0 6px 18px rgba(0,0,0,.18); flex-wrap: wrap;
}
.filter { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 6px 0 10px; }
.filter input { flex: 1; min-width: 160px; }
.logg-topp { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.slett-rad { margin-top: 8px; }
.knapp.fare { color: var(--ts-bad); border-color: var(--ts-bad); }
.logg { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.logg li { border: 1px solid var(--ts-linje); border-left: 4px solid var(--ts-info); border-radius: 8px; padding: 8px 10px; cursor: pointer; }
.logg li.warn { border-left-color: var(--ts-warn); } .logg li.bad { border-left-color: var(--ts-bad); }
.logg .topp { display: flex; align-items: flex-start; gap: 10px; }
.logg .tekst { flex: 1; min-width: 0; }
.logg .prio { --mdc-icon-size: 18px; color: var(--ts-info); margin-top: 2px; }
.logg li.warn .prio { color: var(--ts-warn); } .logg li.bad .prio { color: var(--ts-bad); }
.logg .merker { display: flex; gap: 4px; color: var(--ts-dempet); --mdc-icon-size: 16px; }
.detaljer { margin: 8px 0 2px 28px; font-size: 13px; display: flex; flex-direction: column; gap: 3px; }
.hendelser { margin: 4px 0 0; padding-left: 18px; }
.skjema { display: flex; flex-direction: column; gap: 14px; margin-top: 6px; }
.felt { display: flex; flex-direction: column; gap: 5px; }
.felt > label { font-size: 14px; font-weight: 500; }
.felt.endret > label::after { content: " • endret"; color: var(--primary-color); font-weight: 400; font-size: 12px; }
.felt select, .felt input[type=text] { max-width: 420px; }
.tall { display: flex; align-items: center; gap: 6px; }
.entitet-sok { position: relative; display: flex; align-items: center; max-width: 520px; }
.entitet-sok ha-icon { position: absolute; left: 10px; --mdc-icon-size: 18px; color: var(--ts-dempet); pointer-events: none; }
.entitet-sok input { width: 100%; padding-left: 34px; }
.entitet-treff {
  list-style: none; margin: 4px 0 0; padding: 4px; max-width: 520px; max-height: 320px; overflow-y: auto;
  border: 1px solid var(--ts-linje); border-radius: 8px; background: var(--ts-kort);
}
.entitet-treff li { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 7px 8px; border-radius: 6px; cursor: pointer; }
.entitet-treff li:hover { background: color-mix(in srgb, var(--primary-color) 10%, transparent); }
.entitet-treff li.tom { cursor: default; }
.entitet-treff li.tom:hover { background: none; }
.chip.valgt-entitet { padding: 4px 6px 4px 10px; }
.chip.valgt-entitet > span { display: flex; flex-direction: column; line-height: 1.25; }
.chip.valgt-entitet small { font-size: 11px; color: var(--ts-dempet); }
.tall input { width: 110px; }
.seksjon-lagre { display: flex; justify-content: flex-end; gap: 8px; margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--ts-linje); }
.toast {
  position: fixed; left: 50%; bottom: 20px; transform: translateX(-50%); z-index: 10; padding: 10px 18px; border-radius: 8px;
  background: var(--primary-text-color); color: var(--primary-background-color); font-size: 14px; box-shadow: 0 6px 18px rgba(0,0,0,.25);
  max-width: calc(100vw - 32px);
}
.toast.feil { background: var(--ts-bad); color: #fff; }
@media (max-width: 600px) {
  .innhold { padding: 8px 8px 96px; }
  .kort { padding: 12px; }
  .fane span:not(.al-teller) { display: none; }
  .fane.aktiv span { display: inline; }
  .volum { grid-template-columns: 1fr 54px; }
  .volum label { grid-column: 1 / -1; }
  .liste li { flex-wrap: wrap; }
  .rolle-valg { width: 100%; justify-content: flex-start; }
  .toolbar .chips .chip:not(.bad) { display: none; }
  .forklaring { grid-template-columns: 1fr; }
  .forklaring dd { margin-bottom: 6px; }
}
`;

if (!customElements.get("tts-soner-panel")) {
  customElements.define("tts-soner-panel", TtsSonerPanel);
}
