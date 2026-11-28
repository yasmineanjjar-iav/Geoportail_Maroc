"use strict";
/* Géoportail environnemental et climatique du Maroc (zone test : bassin du Sebou).
   OpenLayers 10 + GeoServer (WMS, WFS, WPS, WMTS) relayé par scripts/serveur_local.py (adresse /geoserver/). */

const GS = "/geoserver";
const WS = "geoportail";
const PROJ = "EPSG:3857";
const DATES = ["2000-07-01"].concat(Array.from({ length: 12 }, (_, i) => `${2030 + 5 * i}-07-01`));
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const fmt = (v, n = 2) => Number(v).toLocaleString("fr-FR", { maximumFractionDigits: n });
const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const libelleDate = (d) => { const a = Number(d.slice(0, 4)); return a === 2000 ? "1985-2014 (référence)" : `${a - 14}-${a + 15}`; };

/* ---------------------------------------------------------------- catalogue des couches */
const GROUPES = ["Érosion", "Facteurs et données d'entrée", "Biomasse aérienne (AGB)", "Projections climatiques (dimension TIME)"];
const C5 = { 1: "très faible (< 5 t/ha/an)", 2: "faible (5 à 10)", 3: "modérée (10 à 20)", 4: "forte (20 à 50)", 5: "très forte (> 50)" };
const C6 = { 1: "négligeable (≤ 50 m³/km²/an)", 2: "très faible (50 à 500)", 3: "faible (500 à 1 500)", 4: "modérée (1 500 à 5 000)", 5: "forte (5 000 à 20 000)", 6: "très forte (> 20 000)" };
const CAGB = { 1: "moins de 10 t/ha", 2: "10 à 30", 3: "30 à 60", 4: "60 à 100", 5: "plus de 100 t/ha" };
const OCC = { 10: "arbres", 20: "arbustes", 30: "prairies", 40: "cultures", 50: "zones bâties", 60: "sol nu", 80: "eau permanente", 90: "zones humides" };
const VARIABLES = {
  dT: { nom: "Variation de la température", unite: "°C" },
  dP: { nom: "Variation de la pluie annuelle", unite: "%" },
  secheresse: { nom: "Années sèches (SPI annuel ≤ -1)", unite: "% des années" },
};
const SCENARIOS = { ssp245: "SSP2-4.5", ssp585: "SSP5-8.5" };
const COUCHES = [
  { id: "erosion_rusle_classes", titre: "Érosion RUSLE : classes", g: 0, etiq: C5, opacite: 0.75, defaut: true, mots: "érosion rusle classes perte de sol" },
  { id: "erosion_rusle_t_ha_an", titre: "Érosion RUSLE (t/ha/an)", g: 0, unite: "t/ha/an", opacite: 0.75, mots: "érosion rusle perte de sol" },
  { id: "erosion_gavrilovic_classes", titre: "Érosion de Gavrilović : classes", g: 0, etiq: C6, opacite: 0.75, mots: "érosion gavrilovic epm sédiments classes" },
  { id: "erosion_gavrilovic_m3_km2_an", titre: "Érosion de Gavrilović (m³/km²/an)", g: 0, unite: "m³/km²/an", opacite: 0.75, mots: "érosion gavrilovic epm sédiments" },
  { id: "erosion_sousbassins", titre: "Sous-bassins : érosion par méthode", g: 0, vecteur: true, opacite: 0.7, mots: "sous-bassins musle rusle gavrilovic consensus",
    styles: [{ id: "gp_sousbassins_rusle", nom: "RUSLE" }, { id: "gp_sousbassins_gavrilovic", nom: "Gavrilović" },
             { id: "gp_sousbassins_musle", nom: "MUSLE" }, { id: "gp_sousbassins_consensus", nom: "Consensus des méthodes" }] },
  { id: "facteur_R", titre: "Facteur R (érosivité des pluies)", g: 1, unite: "MJ mm ha⁻¹ h⁻¹ an⁻¹", restreinte: true, mots: "facteur r érosivité pluie rusle" },
  { id: "facteur_K", titre: "Facteur K (érodibilité du sol)", g: 1, unite: "t ha h ha⁻¹ MJ⁻¹ mm⁻¹", restreinte: true, mots: "facteur k érodibilité sol rusle" },
  { id: "facteur_LS", titre: "Facteur LS (pente)", g: 1, unite: "", restreinte: true, mots: "facteur ls pente relief rusle" },
  { id: "facteur_C_ndvi", titre: "Facteur C (déduit du NDVI)", g: 1, unite: "", restreinte: true, mots: "facteur c végétation ndvi rusle" },
  { id: "ndvi_moyen_2025", titre: "NDVI moyen 2025 (Sentinel-2)", g: 1, unite: "", restreinte: true, mots: "ndvi végétation sentinel" },
  { id: "occupation_sol_2021", titre: "Occupation du sol 2021 (WorldCover)", g: 1, etiq: OCC, opacite: 0.7, mots: "occupation du sol worldcover forêt cultures" },
  { id: "mnt_altitude_m", titre: "Altitude (MNT Copernicus)", g: 1, unite: "m", opacite: 0.7, mots: "altitude mnt relief" },
  { id: "agb_methode2_rf", titre: "AGB : méthode 2, forêt aléatoire", g: 2, unite: "t/ha", opacite: 0.85, mots: "biomasse aérienne agb forêt aléatoire carbone" },
  { id: "agb_methode1_ndvi", titre: "AGB : méthode 1, relation NDVI", g: 2, unite: "t/ha", opacite: 0.85, mots: "biomasse aérienne agb ndvi" },
  { id: "agb_cci_reference", titre: "AGB : référence ESA CCI Biomass", g: 2, unite: "t/ha", opacite: 0.85, mots: "biomasse aérienne agb esa cci référence" },
  { id: "agb_methode2_classes", titre: "AGB : classes (méthode 2)", g: 2, etiq: CAGB, opacite: 0.85, mots: "biomasse aérienne agb classes" },
];
for (const [v, info] of Object.entries(VARIABLES)) {
  for (const [s, nom] of Object.entries(SCENARIOS)) {
    COUCHES.push({ id: `proj_${v}_${s}`, titre: `${info.nom} : ${nom}`, g: 3, temps: true, unite: info.unite, opacite: 0.8,
                   mots: `projection climat changement climatique ${info.nom} ${nom} cmip6 sécheresse spi` });
  }
}
const parId = (id) => COUCHES.find((c) => c.id === id);

/* ---------------------------------------------------------------- état et carte */
let indexTemps = DATES.length - 1;
let identifiants = null;
let modeTuilesActif = false;
let capsWMTS = null;
let comparaison = null;
let pile = [];
let animation = null;
let dernierResultatWFS = [];
const etat = {};

const vue = new ol.View({ center: ol.proj.fromLonLat([-5.2, 34.1]), zoom: 8, minZoom: 5, maxZoom: 17 });
const fondOSM = new ol.layer.Tile({ source: new ol.source.OSM(), zIndex: 0 });
const srcBassins = new ol.source.Vector();
const srcResultats = new ol.source.Vector();
const srcSelection = new ol.source.Vector();
const trait = (couleur, largeur, remplissage) =>
  new ol.style.Style({ stroke: new ol.style.Stroke({ color: couleur, width: largeur }), fill: remplissage ? new ol.style.Fill({ color: remplissage }) : undefined });
const coucheContours = new ol.layer.Vector({ source: srcBassins, style: trait("rgba(30,30,30,0.9)", 1), visible: false, zIndex: 500 });
const coucheResultats = new ol.layer.Vector({ source: srcResultats, style: trait("#c2185b", 3, "rgba(194,24,91,0.15)"), zIndex: 600 });
const coucheSelection = new ol.layer.Vector({ source: srcSelection, style: trait("#0b5fff", 3), zIndex: 700 });
const carte = new ol.Map({ target: "carte", view: vue, layers: [fondOSM, coucheContours, coucheResultats, coucheSelection] });
carte.addControl(new ol.control.ScaleLine());
carte.addControl(new ol.control.MousePosition({ coordinateFormat: ol.coordinate.createStringXY(4), projection: "EPSG:4326", target: $("#pied") }));

/* ---------------------------------------------------------------- accès à GeoServer (authentification éventuelle) */
const entetes = () => (identifiants ? { Authorization: "Basic " + btoa(`${identifiants.u}:${identifiants.p}`) } : {});

function message(texte, erreur = false) {
  const m = $("#message");
  m.textContent = texte;
  m.className = erreur ? "erreur" : "";
  m.hidden = false;
  clearTimeout(message.t);
  message.t = setTimeout(() => (m.hidden = true), 6000);
}

function chargerImage(image, src) {
  const img = image.getImage();
  fetch(src, { headers: entetes() })
    .then((r) => {
      const type = r.headers.get("Content-Type") || "";
      if (!r.ok || !type.startsWith("image")) throw new Error(`réponse ${r.status} (${type || "type inconnu"})`);
      return r.blob();
    })
    .then((b) => {
      img.addEventListener("load", () => URL.revokeObjectURL(img.src), { once: true });
      img.src = URL.createObjectURL(b);
    })
    .catch((e) => { message(`Couche indisponible : ${e.message}`, true); img.dispatchEvent(new Event("error")); });
}

function sourceWMS(def, temps, style) {
  const params = { LAYERS: `${WS}:${def.id}`, FORMAT: "image/png", TRANSPARENT: true };
  if (def.styles) params.STYLES = style || def.styles[0].id;
  if (def.temps) params.TIME = temps || DATES[indexTemps];
  return new ol.source.ImageWMS({ url: `${GS}/wms`, params, ratio: 1, serverType: "geoserver", imageLoadFunction: chargerImage });
}

COUCHES.forEach((def) => {
  const wms = new ol.layer.Image({ source: sourceWMS(def), opacity: def.opacite ?? 0.8, visible: false });
  etat[def.id] = { def, wms, tuile: null, visible: false };
  carte.addLayer(wms);
});

/* ---------------------------------------------------------------- visibilité, ordre, tuiles WMTS */
function majOrdre() {
  pile.forEach((id, i) => { const e = etat[id]; e.wms.setZIndex(i + 1); if (e.tuile) e.tuile.setZIndex(i + 1); });
}
function appliquerVisibilite(e) {
  const t = modeTuilesActif && !!e.tuile;
  e.wms.setVisible(e.visible && !t);
  if (e.tuile) e.tuile.setVisible(e.visible && t);
}
const eligibleTuile = (d) => !d.temps && !d.restreinte && !d.styles;
function creerTuile(e) {
  if (e.tuile || !eligibleTuile(e.def) || !capsWMTS) return;
  let options = null;
  try { options = ol.source.WMTS.optionsFromCapabilities(capsWMTS, { layer: `${WS}:${e.def.id}`, matrixSet: "EPSG:900913", format: "image/png" }); } catch (x) { options = null; }
  if (!options) { message(`Pas de tuiles WMTS pour « ${e.def.titre} » : le WMS est utilisé.`, true); return; }
  e.tuile = new ol.layer.Tile({ source: new ol.source.WMTS(options), opacity: e.wms.getOpacity(), visible: false });
  carte.addLayer(e.tuile);
}
async function activerTuiles(actif) {
  if (actif && !capsWMTS) {
    try {
      const r = await fetch(`${GS}/gwc/service/wmts?REQUEST=GetCapabilities`);
      capsWMTS = new ol.format.WMTSCapabilities().read(await r.text());
    } catch (e) { message(`Capacités WMTS indisponibles : ${e.message}`, true); $("#tuiles").checked = false; return; }
  }
  modeTuilesActif = actif;
  Object.values(etat).forEach((e) => { if (actif && e.visible) creerTuile(e); appliquerVisibilite(e); });
  majOrdre();
  message(actif ? "Mode tuiles activé (WMTS, GeoWebCache)" : "Mode WMS activé");
}
function basculer(id, visible) {
  const e = etat[id];
  e.visible = visible;
  if (visible && modeTuilesActif) creerTuile(e);
  pile = pile.filter((x) => x !== id);
  if (visible) pile.push(id);
  appliquerVisibilite(e);
  majOrdre();
  majTemps();
}
function opacite(id, v) { const e = etat[id]; e.wms.setOpacity(v); if (e.tuile) e.tuile.setOpacity(v); }

/* ---------------------------------------------------------------- dimension TIME */
const couchesTemps = () => Object.values(etat).filter((e) => e.def.temps);
function majTemps() {
  const actives = pile.some((id) => etat[id].def.temps);
  $("#temps").hidden = !actives || !!comparaison;
  appliquerTemps();
}
function appliquerTemps() {
  const d = DATES[indexTemps];
  couchesTemps().forEach((e) => e.wms.getSource().updateParams({ TIME: d }));
  $("#temps-curseur").value = indexTemps;
  $("#temps-etiquette").textContent = `Fenêtre ${libelleDate(d)} (TIME = ${d})`;
}
$("#temps-curseur").addEventListener("input", (ev) => { indexTemps = Number(ev.target.value); appliquerTemps(); });
$("#temps-play").addEventListener("click", () => {
  if (animation) { clearInterval(animation); animation = null; $("#temps-play").textContent = "▶"; return; }
  $("#temps-play").textContent = "⏸";
  animation = setInterval(() => { indexTemps = (indexTemps + 1) % DATES.length; appliquerTemps(); }, 1800);
});

/* ---------------------------------------------------------------- liste des couches */
function urlLegende(id, style) {
  return `${GS}/wms?REQUEST=GetLegendGraphic&VERSION=1.0.0&FORMAT=image/png&WIDTH=18&HEIGHT=18&LAYER=${WS}:${id}` +
         (style ? `&STYLE=${style}` : "") + "&LEGEND_OPTIONS=fontAntiAliasing:true";
}
async function chargerLegende(def, conteneur) {
  const style = def.styles ? etat[def.id].wms.getSource().getParams().STYLES : null;
  try {
    const r = await fetch(urlLegende(def.id, style), { headers: entetes() });
    if (!r.ok || !(r.headers.get("Content-Type") || "").startsWith("image")) throw new Error("légende indisponible");
    conteneur.innerHTML = `<img alt="Légende de ${esc(def.titre)}" src="${URL.createObjectURL(await r.blob())}">`;
  } catch (e) { conteneur.textContent = "Légende indisponible."; }
}
function ligneCouche(def) {
  const div = document.createElement("div");
  div.className = "couche";
  div.dataset.id = def.id;
  div.dataset.texte = `${def.titre} ${def.mots || ""} ${def.id}`.toLowerCase();
  const styles = def.styles ? `<select class="style">${def.styles.map((s) => `<option value="${s.id}">${esc(s.nom)}</option>`).join("")}</select>` : "";
  div.innerHTML = `
    <div class="ligne">
      <label><input type="checkbox" ${def.restreinte && !identifiants ? "disabled" : ""}> ${esc(def.titre)}
        ${def.restreinte ? '<span class="verrou" title="Couche réservée : connexion analyste">🔒</span>' : ""}</label>
      <button class="mini" data-act="fiche" title="Fiche de métadonnées ISO 19115">ⓘ</button>
      <button class="mini" data-act="legende" title="Légende">▤</button>
    </div>
    <div class="reglages"><input type="range" min="0" max="1" step="0.05" value="${def.opacite ?? 0.8}" title="Transparence">${styles}</div>
    <div class="legende" hidden></div>`;
  const checkbox = $("input[type=checkbox]", div);
  checkbox.addEventListener("change", () => basculer(def.id, checkbox.checked));
  $("input[type=range]", div).addEventListener("input", (ev) => opacite(def.id, Number(ev.target.value)));
  const sel = $("select.style", div);
  if (sel) sel.addEventListener("change", () => {
    etat[def.id].wms.getSource().updateParams({ STYLES: sel.value });
    if (!$(".legende", div).hidden) chargerLegende(def, $(".legende", div));
  });
  $("[data-act=fiche]", div).addEventListener("click", () => afficherFiche(def));
  $("[data-act=legende]", div).addEventListener("click", () => {
    const l = $(".legende", div);
    l.hidden = !l.hidden;
    if (!l.hidden) chargerLegende(def, l);
  });
  return div;
}
function construireListe() {
  const conteneur = $("#liste-couches");
  conteneur.innerHTML = "";
  GROUPES.forEach((nom, gi) => {
    const sect = document.createElement("section");
    sect.className = "groupe";
    sect.innerHTML = `<h3>${esc(nom)}</h3>`;
    COUCHES.filter((c) => c.g === gi).forEach((def) => sect.appendChild(ligneCouche(def)));
    conteneur.appendChild(sect);
  });
}
function restaurerCases() {
  pile.forEach((id) => { const c = $(`.couche[data-id="${id}"] input[type=checkbox]`); if (c) c.checked = true; });
}
$("#recherche").addEventListener("input", (ev) => {
  const q = ev.target.value.trim().toLowerCase();
  $$(".couche").forEach((c) => (c.hidden = !!q && !c.dataset.texte.includes(q)));
  $$(".groupe").forEach((g) => (g.hidden = $$(".couche", g).every((c) => c.hidden)));
});
$("#fond").addEventListener("change", (ev) => fondOSM.setVisible(ev.target.value === "osm"));
$("#contours").addEventListener("change", (ev) => coucheContours.setVisible(ev.target.checked));
$("#tuiles").addEventListener("change", (ev) => activerTuiles(ev.target.checked));

/* ---------------------------------------------------------------- connexion analyste (couches réservées) */
$("#btn-connexion").addEventListener("click", async () => {
  const u = $("#id-user").value.trim(), p = $("#id-mdp").value;
  const etatEl = $("#etat-connexion");
  if (identifiants) { identifiants = null; etatEl.textContent = "Déconnecté."; $("#btn-connexion").textContent = "Se connecter"; deconnecter(); return; }
  try {
    const r = await fetch(`${GS}/wms?service=WMS&version=1.1.1&request=GetCapabilities`, { headers: { Authorization: "Basic " + btoa(`${u}:${p}`) } });
    const texte = await r.text();
    if (!r.ok || !texte.includes(`${WS}:facteur_R`)) throw new Error("identifiants refusés ou compte sans accès aux couches réservées");
    identifiants = { u, p };
    etatEl.textContent = `Connecté : ${u} (couches réservées disponibles).`;
    $("#btn-connexion").textContent = "Se déconnecter";
    $$(".couche").forEach((c) => { if (parId(c.dataset.id).restreinte) $("input[type=checkbox]", c).disabled = false; });
    message("Connexion réussie : les 5 couches réservées sont disponibles.");
  } catch (e) { etatEl.textContent = `Échec : ${e.message}`; }
});
function deconnecter() {
  Object.values(etat).forEach((e) => { if (e.def.restreinte && e.visible) { basculer(e.def.id, false); const c = $(`.couche[data-id="${e.def.id}"] input[type=checkbox]`); if (c) c.checked = false; } });
  $$(".couche").forEach((c) => { if (parId(c.dataset.id).restreinte) $("input[type=checkbox]", c).disabled = true; });
  $("#id-mdp").value = "";
}

/* ---------------------------------------------------------------- fiche de métadonnées ISO 19115 */
async function afficherFiche(def) {
  const dlg = $("#fiche"), cont = $("#fiche-contenu");
  cont.innerHTML = "<p>Chargement de la fiche ISO 19115...</p>";
  dlg.showModal();
  try {
    const r = await fetch(`${GS}/www/metadata/${def.id}.xml`);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const doc = new DOMParser().parseFromString(await r.text(), "application/xml");
    if (doc.getElementsByTagName("parsererror").length) throw new Error("XML invalide");
    const t = (nom, ctx = doc) => { const e = ctx.getElementsByTagName(nom)[0]; return e ? e.textContent.trim() : ""; };
    const tous = (nom, ctx = doc) => Array.from(ctx.getElementsByTagName(nom));
    const contact = doc.getElementsByTagName("gmd:contact")[0];
    const periode = t("gml:beginPosition") ? `${t("gml:beginPosition")} → ${t("gml:endPosition")}` : "non précisée (voir la généalogie)";
    const etapes = tous("gmd:processStep").map((s) => `<li>${esc(t("gmd:description", s))}</li>`).join("");
    const sources = tous("gmd:LI_Source").map((s) => `<li><b>${esc(t("gmd:description", s))}</b><br><small>${esc(t("gmd:otherCitationDetails", s))}</small></li>`).join("");
    cont.innerHTML = `
      <h2>${esc(t("gmd:title"))}</h2>
      <p>${esc(t("gmd:abstract"))}</p>
      <table>
        <tr><th>Couche GeoServer</th><td>${WS}:${def.id}</td></tr>
        <tr><th>Mots-clés</th><td>${tous("gmd:keyword").map((k) => esc(k.textContent.trim())).join(", ")}</td></tr>
        <tr><th>Système de coordonnées</th><td>${esc(t("gmd:RS_Identifier").replace(/\s+/g, " "))}</td></tr>
        <tr><th>Résolution d'origine</th><td>${t("gco:Distance") ? fmt(t("gco:Distance"), 0) + " m" : "sans objet (vecteur)"}</td></tr>
        <tr><th>Étendue géographique</th><td>O ${fmt(t("gmd:westBoundLongitude"), 4)} / E ${fmt(t("gmd:eastBoundLongitude"), 4)} / S ${fmt(t("gmd:southBoundLatitude"), 4)} / N ${fmt(t("gmd:northBoundLatitude"), 4)}</td></tr>
        <tr><th>Étendue temporelle</th><td>${esc(periode)}</td></tr>
        <tr><th>Fiche créée le</th><td>${esc(t("gmd:dateStamp"))}</td></tr>
      </table>
      <h3>Méthode de production</h3><ol>${etapes}</ol>
      <h3>Unité et limites</h3><p>${esc(t("gmd:supplementalInformation"))}</p>
      <h3>Sources et licences</h3><ul>${sources}</ul>
      <h3>Conditions d'utilisation</h3><p>${esc(t("gmd:otherConstraints"))}</p>
      <h3>Responsable des données</h3><p>${esc(t("gmd:individualName", contact))}, ${esc(t("gmd:organisationName", contact))} · ${esc(t("gmd:electronicMailAddress", contact))}</p>
      <p><a href="${GS}/www/metadata/${def.id}.xml" target="_blank">Télécharger la fiche ISO 19115 (XML)</a> ·
         <a href="${GS}/wms?service=WMS&version=1.3.0&request=GetCapabilities" target="_blank">GetCapabilities du service WMS</a></p>`;
  } catch (e) { cont.innerHTML = `<p style="color:#b00020">Fiche indisponible : ${esc(e.message)}</p>`; }
}
$("#fiche-fermer").addEventListener("click", () => $("#fiche").close());

/* ---------------------------------------------------------------- information au clic (GetFeatureInfo) */
function formaterValeur(def, props) {
  if (def.vecteur) return null;
  const v = Number(Object.values(props)[0]);
  if (!Number.isFinite(v) || v <= -9000) return "pas de donnée";
  if (def.etiq) return `${fmt(v, 0)} : ${esc(def.etiq[Math.round(v)] || "")}`;
  return `${fmt(v)} ${esc(def.unite || "")}`.trim();
}
async function cliquer(coord, enComparaison) {
  const panneau = $("#info-clic");
  panneau.hidden = false;
  panneau.innerHTML = '<button class="fermer" id="info-fermer">✕</button>Interrogation en cours...';
  const lonlat = ol.proj.toLonLat(coord);
  const resolution = vue.getResolution();
  const cibles = enComparaison && comparaison
    ? [comparaison.G, comparaison.D]
    : pile.slice().reverse().map((id) => ({ def: etat[id].def, source: etat[id].wms.getSource(), temps: etat[id].def.temps }));
  const f = srcBassins.getFeaturesAtCoordinate(coord)[0];
  srcSelection.clear();
  let html = `<button class="fermer" id="info-fermer">✕</button><b>Longitude ${lonlat[0].toFixed(4)}, latitude ${lonlat[1].toFixed(4)}</b>`;
  if (f) {
    srcSelection.addFeature(f.clone());
    const p = f.getProperties();
    html += `<p>Sous-bassin n° <b>${p.id}</b> (${fmt(p.surf_km2, 0)} km²)
      <button id="vers-wps" data-id="${p.id}">Statistique zonale (WPS)</button></p>`;
  }
  if (!cibles.length) html += "<p class='aide'>Aucune couche visible : coche une couche pour l'interroger.</p>";
  html += "<table><tr><th>Couche</th><th>Valeur</th></tr>";
  for (const c of cibles) {
    const url = c.source.getFeatureInfoUrl(coord, resolution, PROJ, { INFO_FORMAT: "application/json", FEATURE_COUNT: 1 });
    let ligne = "indisponible";
    try {
      const r = await fetch(url, { headers: entetes() });
      const j = await r.json();
      const props = j.features && j.features[0] ? j.features[0].properties : null;
      if (!props) ligne = "pas de donnée";
      else if (c.def.vecteur) {
        ligne = `RUSLE ${fmt(props.rusle_tha, 1)} · Gavrilović ${fmt(props.gav_tha, 1)} · MUSLE ${fmt(props.musle_tha, 1)} t/ha/an · consensus ${props.nb_top10}/3`;
      } else ligne = formaterValeur(c.def, props);
    } catch (e) { ligne = "indisponible"; }
    const date = c.def.temps ? ` <small>(${libelleDate(c.source.getParams().TIME)})</small>` : "";
    html += `<tr><td>${esc(c.def.titre)}${date}</td><td>${ligne}</td></tr>`;
  }
  panneau.innerHTML = html + "</table>";
}
document.addEventListener("click", (ev) => {
  if (ev.target.id === "info-fermer") { $("#info-clic").hidden = true; srcSelection.clear(); }
  if (ev.target.id === "vers-wps") { allerOnglet("wps"); $("#wps-zone").value = ev.target.dataset.id; }
});
carte.on("singleclick", (ev) => cliquer(ev.coordinate, false));

/* ---------------------------------------------------------------- comparaison de cartes synchronisées */
function remplirComparaison() {
  const options = COUCHES.filter((c) => !c.restreinte).map((c) => `<option value="${c.id}">${esc(c.titre)}</option>`).join("");
  const dates = DATES.map((d) => `<option value="${d}">${libelleDate(d)}</option>`).join("");
  ["g", "d"].forEach((s) => { $(`#cmp-${s}`).innerHTML = options; $(`#cmp-${s}-temps`).innerHTML = dates; $(`#cmp-${s}-temps`).value = DATES[DATES.length - 1]; });
  $("#cmp-g").value = "proj_dT_ssp245";
  $("#cmp-d").value = "proj_dT_ssp585";
  const maj = (s) => { $(`#cmp-${s}-temps`).disabled = !parId($(`#cmp-${s}`).value).temps; };
  ["g", "d"].forEach((s) => { $(`#cmp-${s}`).addEventListener("change", () => maj(s)); maj(s); });
}
function nouvelleCarte(cible, idSel, idTemps, etiquette) {
  const def = parId($(idSel).value);
  const temps = $(idTemps).value;
  const source = sourceWMS(def, temps);
  const couche = new ol.layer.Image({ source, opacity: 0.9, zIndex: 10 });
  const m = new ol.Map({ target: cible, view: vue, layers: [new ol.layer.Tile({ source: new ol.source.OSM() }), couche,
    new ol.layer.Vector({ source: srcBassins, style: trait("rgba(30,30,30,0.8)", 1), zIndex: 500 })] });
  m.on("singleclick", (ev) => cliquer(ev.coordinate, true));
  $(etiquette).textContent = def.titre + (def.temps ? ` · ${libelleDate(temps)}` : "");
  return { map: m, def, source };
}
function lancerComparaison() {
  arreterComparaison();
  comparaison = {
    G: nouvelleCarte("carteG", "#cmp-g", "#cmp-g-temps", "#etiquette-g"),
    D: nouvelleCarte("carteD", "#cmp-d", "#cmp-d-temps", "#etiquette-d"),
  };
  $("#carte").hidden = true;
  $("#comparaison").hidden = false;
  $("#temps").hidden = true;
  $("#btn-comparer").textContent = "Arrêter la comparaison";
}
function arreterComparaison() {
  if (!comparaison) return;
  comparaison.G.map.setTarget(null);
  comparaison.D.map.setTarget(null);
  comparaison = null;
  $("#comparaison").hidden = true;
  $("#carte").hidden = false;
  carte.updateSize();
  $("#btn-comparer").textContent = "Lancer la comparaison";
  majTemps();
}
$("#btn-comparer").addEventListener("click", () => (comparaison ? arreterComparaison() : lancerComparaison()));

/* ---------------------------------------------------------------- requêtes WFS avec filtre CQL */
const CHAMPS_WFS = [["rusle_tha", "Érosion RUSLE (t/ha/an)"], ["gav_tha", "Érosion Gavrilović (t/ha/an)"], ["musle_tha", "Érosion MUSLE (t/ha/an)"],
  ["nb_top10", "Consensus (nombre de méthodes, 0 à 3)"], ["surf_km2", "Surface (km²)"], ["pluie_mm", "Pluie annuelle (mm)"],
  ["cl_rusle", "Classe RUSLE (1 à 5)"], ["cl_gav", "Classe Gavrilović (1 à 5)"], ["cl_musle", "Classe MUSLE (1 à 5)"], ["id", "Numéro de sous-bassin"]];
$("#wfs-champ").innerHTML = CHAMPS_WFS.map(([c, l]) => `<option value="${c}">${esc(l)}</option>`).join("");
function construireCQL() {
  let cql = $("#wfs-cql").value.trim();
  if (!cql && $("#wfs-val").value.trim()) {
    const champ = $("#wfs-champ").value, op = $("#wfs-op").value;
    if (champ === "id") {
      const ids = $("#wfs-val").value.split(/[\s,;]+/).filter(Boolean).map(Number).filter(Number.isFinite);
      if (!ids.length) throw new Error("Saisis au moins un numéro de sous-bassin.");
      cql = ids.map((i) => `id=${i}`).join(" OR ");
    } else {
      const v = Number($("#wfs-val").value.replace(",", "."));
      if (!Number.isFinite(v)) throw new Error("La valeur doit être un nombre.");
      cql = `${champ}${op}${v}`;
    }
  }
  if ($("#wfs-vue").checked) {
    const [o, s, e, n] = ol.proj.transformExtent(vue.calculateExtent(carte.getSize()), PROJ, "EPSG:4326");
    const bbox = `BBOX(the_geom,${o.toFixed(5)},${s.toFixed(5)},${e.toFixed(5)},${n.toFixed(5)})`;
    cql = cql ? `(${cql}) AND ${bbox}` : bbox;
  }
  return cql;
}
async function lancerWFS() {
  const res = $("#wfs-res");
  try {
    const cql = construireCQL();
    let url = `${GS}/wfs?service=WFS&version=1.1.0&request=GetFeature&typeName=${WS}:erosion_sousbassins&outputFormat=application/json`;
    if (cql) url += `&CQL_FILTER=${encodeURIComponent(cql)}`;
    $("#wfs-requete").textContent = `Filtre CQL envoyé : ${cql || "(aucun : tous les sous-bassins)"}`;
    res.textContent = "Requête en cours...";
    const r = await fetch(url, { headers: entetes() });
    const j = await r.json();
    const f = new ol.format.GeoJSON().readFeatures(j, { dataProjection: "EPSG:4326", featureProjection: PROJ });
    dernierResultatWFS = f;
    srcResultats.clear();
    srcResultats.addFeatures(f);
    if (!f.length) { res.innerHTML = "<p><b>Aucun sous-bassin ne correspond.</b></p>"; $("#wfs-export").hidden = true; return; }
    vue.fit(srcResultats.getExtent(), { padding: [50, 50, 50, 50], maxZoom: 10, duration: 400 });
    const lignes = f.slice().sort((a, b) => a.get("id") - b.get("id")).map((x) => {
      const p = x.getProperties();
      return `<tr data-i="${f.indexOf(x)}"><td>${p.id}</td><td>${fmt(p.surf_km2, 0)}</td><td>${fmt(p.rusle_tha, 1)}</td><td>${fmt(p.gav_tha, 1)}</td><td>${fmt(p.musle_tha, 1)}</td><td>${p.nb_top10}</td></tr>`;
    }).join("");
    res.innerHTML = `<p><b>${f.length}</b> sous-bassin(s) (clic sur une ligne pour zoomer)</p>
      <table><tr><th>N°</th><th>km²</th><th>RUSLE</th><th>Gavrilović</th><th>MUSLE</th><th>Consensus</th></tr>${lignes}</table>
      <p class="aide">Érosion moyenne en t/ha/an.</p>`;
    $("#wfs-export").hidden = false;
  } catch (e) { res.innerHTML = `<p style="color:#b00020">Erreur : ${esc(e.message)}</p>`; }
}
$("#wfs-go").addEventListener("click", lancerWFS);
$("#wfs-clear").addEventListener("click", () => { srcResultats.clear(); $("#wfs-res").innerHTML = ""; $("#wfs-requete").textContent = ""; $("#wfs-export").hidden = true; dernierResultatWFS = []; });
$("#wfs-res").addEventListener("click", (ev) => {
  const tr = ev.target.closest("tr[data-i]");
  if (tr) vue.fit(dernierResultatWFS[Number(tr.dataset.i)].getGeometry().getExtent(), { padding: [60, 60, 60, 60], maxZoom: 11, duration: 400 });
});
function telecharger(nom, contenu, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([contenu], { type }));
  a.download = nom;
  a.click();
  URL.revokeObjectURL(a.href);
}
$("#wfs-csv").addEventListener("click", () => {
  const cols = ["id", "surf_km2", "pluie_mm", "relief_m", "rusle_tha", "gav_tha", "musle_tha", "nb_top10", "cl_rusle", "cl_gav", "cl_musle"];
  const lignes = dernierResultatWFS.map((f) => cols.map((c) => f.get(c)).join(";"));
  telecharger("sousbassins_selection.csv", "\ufeff" + [cols.join(";")].concat(lignes).join("\n"), "text/csv;charset=utf-8");
});
$("#wfs-json").addEventListener("click", () => telecharger("sousbassins_selection.geojson",
  new ol.format.GeoJSON().writeFeatures(dernierResultatWFS, { dataProjection: "EPSG:4326", featureProjection: PROJ }), "application/geo+json"));

/* ---------------------------------------------------------------- traitement WPS : statistique zonale */
const COUCHES_WPS = [["erosion_rusle_t_ha_an", "Érosion RUSLE (t/ha/an)", "t/ha/an", "erosion_rusle_classes"],
  ["erosion_gavrilovic_m3_km2_an", "Érosion de Gavrilović (m³/km²/an)", "m³/km²/an", "erosion_gavrilovic_classes"],
  ["mnt_altitude_m", "Altitude (m)", "m", null]];
$("#wps-couche").innerHTML = COUCHES_WPS.map(([id, l]) => `<option value="${id}">${esc(l)}</option>`).join("");
const BBOX_WPS = [-6.7755, 33.0144, -3.7731, 35.1483];
const attrXml = (s) => s.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");
const urlWcs = (id) => `http://geoserver/wcs?service=WCS&version=1.0.0&request=GetCoverage&coverage=${WS}:${id}&crs=EPSG:4326&bbox=${BBOX_WPS.join(",")}&width=1000&height=711&format=GeoTIFF`;
function requeteWPS(couche, classes, zone) {
  const wfs = `http://geoserver/wfs?service=WFS&version=1.0.0&request=GetFeature&typeName=${WS}:erosion_sousbassins&outputFormat=GML2&CQL_FILTER=${encodeURIComponent("id=" + zone)}`;
  const cl = classes ? `<wps:Input><ows:Identifier>classification</ows:Identifier><wps:Reference mimeType="image/tiff" xlink:href="${attrXml(urlWcs(classes))}" method="GET"/></wps:Input>` : "";
  return `<?xml version="1.0" encoding="UTF-8"?><wps:Execute version="1.0.0" service="WPS" xmlns:wps="http://www.opengis.net/wps/1.0.0" xmlns:ows="http://www.opengis.net/ows/1.1" xmlns:xlink="http://www.w3.org/1999/xlink"><ows:Identifier>ras:RasterZonalStatistics</ows:Identifier><wps:DataInputs><wps:Input><ows:Identifier>data</ows:Identifier><wps:Reference mimeType="image/tiff" xlink:href="${attrXml(urlWcs(couche))}" method="GET"/></wps:Input><wps:Input><ows:Identifier>zones</ows:Identifier><wps:Reference mimeType="text/xml; subtype=wfs-collection/1.0" xlink:href="${attrXml(wfs)}" method="GET"/></wps:Input>${cl}</wps:DataInputs><wps:ResponseForm><wps:RawDataOutput mimeType="application/json"><ows:Identifier>statistics</ows:Identifier></wps:RawDataOutput></wps:ResponseForm></wps:Execute>`;
}
function fusionner(elements, filtrer) {
  let l = elements.map((f) => f.properties);
  if (filtrer) l = l.filter((p) => { const k = Object.keys(p).find((c) => c.toLowerCase().startsWith("class")); return !k || (p[k] != null && Number(p[k]) !== 0); });
  if (!l.length) return null;
  const n = l.reduce((a, p) => a + Number(p.count), 0), s = l.reduce((a, p) => a + Number(p.sum), 0), m = s / n;
  const v = l.reduce((a, p) => a + Number(p.count) * (Number(p.stddev) ** 2 + Number(p.avg) ** 2), 0) / n - m * m;
  return { count: n, min: Math.min(...l.map((p) => Number(p.min))), max: Math.max(...l.map((p) => Number(p.max))), avg: m, stddev: Math.sqrt(Math.max(v, 0)) };
}
async function lancerWPS() {
  const [couche, libelle, unite, classes] = COUCHES_WPS.find((c) => c[0] === $("#wps-couche").value);
  const zone = $("#wps-zone").value;
  const res = $("#wps-res");
  if (!zone) { res.textContent = "Attends le chargement des sous-bassins, puis choisis-en un."; return; }
  res.textContent = "Calcul en cours (10 à 20 secondes)...";
  const debut = performance.now();
  try {
    const r = await fetch(`${GS}/wps`, { method: "POST", headers: Object.assign({ "Content-Type": "text/xml" }, entetes()), body: requeteWPS(couche, classes, zone) });
    const texte = await r.text();
    let j;
    try { j = JSON.parse(texte); } catch (e) { throw new Error("réponse inattendue : " + texte.slice(0, 300)); }
    const p = fusionner(j.features || [], !!classes);
    if (!p) throw new Error("aucune valeur dans ce sous-bassin");
    const f = srcBassins.getFeatures().find((x) => String(x.get("id")) === String(zone));
    if (f) { srcSelection.clear(); srcSelection.addFeature(f.clone()); vue.fit(f.getGeometry().getExtent(), { padding: [60, 60, 60, 60], maxZoom: 10, duration: 400 }); }
    const ligne = (n, v) => `<tr><th>${n}</th><td>${fmt(v)}</td></tr>`;
    const comp = f ? `<h3>Valeurs moyennes des trois méthodes (calculées en Python à 30 m)</h3>
      <table><tr><th>RUSLE</th><th>Gavrilović</th><th>MUSLE</th></tr><tr><td>${fmt(f.get("rusle_tha"), 1)}</td><td>${fmt(f.get("gav_tha"), 1)}</td><td>${fmt(f.get("musle_tha"), 1)}</td></tr></table><p class="aide">t/ha/an. Pour Gavrilović, 1 m³/km²/an ≈ 0,013 t/ha/an.</p>` : "";
    res.innerHTML = `<p>Sous-bassin <b>${zone}</b> · ${esc(libelle)} · ${((performance.now() - debut) / 1000).toFixed(1)} s</p>
      <table>${ligne("Pixels", p.count)}${ligne("Minimum", p.min)}${ligne("Maximum", p.max)}${ligne("Moyenne (" + unite + ")", p.avg)}${ligne("Écart-type", p.stddev)}</table>${comp}`;
  } catch (e) { res.innerHTML = `<p style="color:#b00020">Erreur WPS : ${esc(e.message)}</p>`; }
}
$("#wps-go").addEventListener("click", lancerWPS);
$("#wps-clear").addEventListener("click", () => { $("#wps-res").innerHTML = ""; srcSelection.clear(); });

/* ---------------------------------------------------------------- onglets et initialisation */
function allerOnglet(nom) {
  $$("#onglets button").forEach((b) => b.classList.toggle("actif", b.dataset.onglet === nom));
  $$(".onglet").forEach((s) => s.classList.toggle("actif", s.id === `onglet-${nom}`));
}
$$("#onglets button").forEach((b) => b.addEventListener("click", () => allerOnglet(b.dataset.onglet)));

construireListe();
remplirComparaison();
COUCHES.filter((c) => c.defaut).forEach((c) => { basculer(c.id, true); });
restaurerCases();
appliquerTemps();
fetch(`${GS}/wfs?service=WFS&version=1.1.0&request=GetFeature&typeName=${WS}:erosion_sousbassins&outputFormat=application/json`)
  .then((r) => r.json())
  .then((j) => {
    srcBassins.addFeatures(new ol.format.GeoJSON().readFeatures(j, { dataProjection: "EPSG:4326", featureProjection: PROJ }));
    const f = srcBassins.getFeatures().sort((a, b) => a.get("id") - b.get("id"));
    $("#wps-zone").innerHTML = f.map((x) => `<option value="${x.get("id")}">Sous-bassin ${x.get("id")} (${fmt(x.get("surf_km2"), 0)} km²)</option>`).join("");
    if (!$("#wps-zone").value && f.length) $("#wps-zone").value = f[0].get("id");
  })
  .catch((e) => message(`Sous-bassins indisponibles : ${e.message}. GeoServer est-il lancé ?`, true));