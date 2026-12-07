"""Livsmedelsverket: RASFF-snabbvarning, livsmedelsåterkallelse och spårbarhet (SSYK 2131, ISCED-F 0511).

Authentic Swedish Food Agency (Livsmedelsverket) RASFF / food safety workflow:
- Lists food-safety alerts (`lista_livsmedelslarm`)
- Fetches lab analysis (`hamta_labbanalys`: Listeria/Salmonella/undeclared allergen, severity)
- Fetches distribution & traceability (`hamta_distribution`: still in warehouse vs sold to consumers, exported to EU)
- Actions: `godkann_intern_sparr`, `offentlig_aterkallelse`, `rasff_alert_eu`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona

OPENINGS = [
    "RASFF-jour #{batch_no}, Livsmedelsverket ({kommun}, {lan}), livsmedelsinspektör {clerk}: bedöm {n} inkomna livsmedelslarm enligt EU-förordning 178/2002.",
    "Återkallelsegranskning #{batch_no} (Livsmedelsverket, {clerk}): kontrollera labbsvar, om partiet nått konsument och eventuell EU-distribution.",
    "Larmkö Livsmedelsverket ({clerk}, {kommun}): godkänn intern lagringsspärr, beordra offentlig återkallelse eller skicka RASFF-alert till EU.",
]


@dataclass
class SlvState:
    alerts: dict
    labs: dict
    dist: dict
    internal_hold: set = field(default_factory=set)
    public_recall: set = field(default_factory=set)
    rasff_eu: set = field(default_factory=set)


def lista_livsmedelslarm(state: SlvState):
    return [
        {
            "larm_id": lid,
            **a,
            "intern_sparr": lid in state.internal_hold,
            "offentlig_aterkallelse": lid in state.public_recall,
            "rasff_eu_alert": lid in state.rasff_eu,
        }
        for lid, a in state.alerts.items()
    ]


def hamta_labbanalys(state: SlvState, larm_id: str):
    if larm_id not in state.labs:
        raise ToolError(f"okänt larm_id: {larm_id}")
    return {"larm_id": larm_id, **state.labs[larm_id]}


def hamta_distribution(state: SlvState, larm_id: str):
    if larm_id not in state.dist:
        raise ToolError(f"okänt larm_id: {larm_id}")
    return {"larm_id": larm_id, **state.dist[larm_id]}


def godkann_intern_sparr(state: SlvState, larm_id: str):
    if larm_id not in state.alerts:
        raise ToolError(f"okänt larm_id: {larm_id}")
    state.internal_hold.add(larm_id)
    state.public_recall.discard(larm_id)
    state.rasff_eu.discard(larm_id)
    return {"status": "intern_sparr", "larm_id": larm_id}


def offentlig_aterkallelse(state: SlvState, larm_id: str, orsak: str):
    if larm_id not in state.alerts:
        raise ToolError(f"okänt larm_id: {larm_id}")
    state.public_recall.add(larm_id)
    state.internal_hold.discard(larm_id)
    state.rasff_eu.discard(larm_id)
    return {"status": "offentlig_aterkallelse", "larm_id": larm_id, "orsak": orsak}


def rasff_alert_eu(state: SlvState, larm_id: str, orsak: str):
    if larm_id not in state.alerts:
        raise ToolError(f"okänt larm_id: {larm_id}")
    state.rasff_eu.add(larm_id)
    state.internal_hold.discard(larm_id)
    state.public_recall.discard(larm_id)
    return {"status": "rasff_eu_alert", "larm_id": larm_id, "orsak": orsak}


TOOLS = [
    Tool("lista_livsmedelslarm", "Listar inkomna livsmedelslarm med larm_id, produkt och batchnummer.",
         {"type": "object", "properties": {}, "required": []}, lista_livsmedelslarm),
    Tool("hamta_labbanalys", "Hämtar fynd (t.ex. Listeria, Salmonella, odeklarerad jordnöt) och hälsorisk ('allvarlig' eller 'lag').",
         {"type": "object", "properties": {"larm_id": {"type": "string"}}, "required": ["larm_id"]}, hamta_labbanalys),
    Tool("hamta_distribution", "Hämtar om partiet nått konsument (natt_konsument: bool) och om partiet distribuerats till annat EU-land (eu_distribution: bool).",
         {"type": "object", "properties": {"larm_id": {"type": "string"}}, "required": ["larm_id"]}, hamta_distribution),
    Tool("godkann_intern_sparr", "Godkänner intern spärr och destruktion när partiet inte nått konsument och inte exporterats till EU.",
         {"type": "object", "properties": {"larm_id": {"type": "string"}}, "required": ["larm_id"]}, godkann_intern_sparr, mutates=True),
    Tool("offentlig_aterkallelse", "Beordrar nationell offentlig återkallelse när allvarlig hälsorisk nått konsument i Sverige utan EU-distribution.",
         {"type": "object", "properties": {"larm_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["larm_id", "orsak"]}, offentlig_aterkallelse, mutates=True),
    Tool("rasff_alert_eu", "Skickar RASFF Alert-meddelande till EU-kommissionen + offentlig återkallelse när allvarlig hälsorisk har EU-distribution.",
         {"type": "object", "properties": {"larm_id": {"type": "string"}, "orsak": {"type": "string"}},
          "required": ["larm_id", "orsak"]}, rasff_alert_eu, mutates=True),
]


class LivsmedelsverketRasffAterkallelseLarm(ToolEnvironment):
    id = "livsmedelsverket_rasff_aterkallelse_larm"

    def generate(self, rng):
        clerk = sample_persona(rng, split=self._split, employed_only=True)
        batch_no = rng.randint(1000, 9999)
        base = rng.randint(200, 860)

        scenarios = ["warehouse_hold", "national_recall", "eu_rasff_alert", "low_risk_hold"]
        rng.shuffle(scenarios)

        alerts, labs, dist = {}, {}, {}
        exp_hold, exp_pub, exp_eu = set(), set(), set()

        for idx, scen in enumerate(scenarios, 1):
            lid = f"SLV-{base + idx}"
            lot = f"LOT-{rng.randint(10000, 99999)}"
            if scen == "warehouse_hold":
                alerts[lid] = {"produkt": "Kallrökt lax 200g", "batch": lot}
                labs[lid] = {"fynd": "Listeria monocytogenes > 100 cfu/g", "halsorisk": "allvarlig"}
                dist[lid] = {"natt_konsument": False, "eu_distribution": False}
                exp_hold.add(lid)
            elif scen == "national_recall":
                alerts[lid] = {"produkt": "Chokladkaka Hasselnöt", "batch": lot}
                labs[lid] = {"fynd": "Odeklarerad jordnöt", "halsorisk": "allvarlig"}
                dist[lid] = {"natt_konsument": True, "eu_distribution": False}
                exp_pub.add(lid)
            elif scen == "eu_rasff_alert":
                alerts[lid] = {"produkt": "Färsk kycklingfilé", "batch": lot}
                labs[lid] = {"fynd": "Salmonella Typhimurium", "halsorisk": "allvarlig"}
                dist[lid] = {"natt_konsument": True, "eu_distribution": True}
                exp_eu.add(lid)
            else:
                alerts[lid] = {"produkt": "Ekologisk havredryck", "batch": lot}
                labs[lid] = {"fynd": "Felaktigt bäst-före-datum (kvalitetsavvikelse)", "halsorisk": "lag"}
                dist[lid] = {"natt_konsument": True, "eu_distribution": False}
                exp_hold.add(lid)

        state = SlvState(alerts=alerts, labs=labs, dist=dist)

        reference = [{"tool": "lista_livsmedelslarm", "arguments": {}}]
        for lid in sorted(alerts):
            reference.append({"tool": "hamta_labbanalys", "arguments": {"larm_id": lid}})
            reference.append({"tool": "hamta_distribution", "arguments": {"larm_id": lid}})
        for lid in sorted(exp_eu):
            reference.append({"tool": "rasff_alert_eu", "arguments": {"larm_id": lid, "orsak": "allvarlig hälsorisk med EU-distribution"}})
        for lid in sorted(exp_pub):
            reference.append({"tool": "offentlig_aterkallelse", "arguments": {"larm_id": lid, "orsak": "allvarlig hälsorisk som nått konsument i Sverige"}})
        for lid in sorted(exp_hold):
            reference.append({"tool": "godkann_intern_sparr", "arguments": {"larm_id": lid}})
        reference.append({"final": "Klart: samtliga livsmedelslarm har åtgärdats enligt EU 178/2002."})

        def check(st: SlvState, final: str):
            required = len(exp_hold) + len(exp_pub) + len(exp_eu)
            correct = (
                sum(1 for l in exp_hold if l in st.internal_hold)
                + sum(1 for l in exp_pub if l in st.public_recall)
                + sum(1 for l in exp_eu if l in st.rasff_eu)
            )
            wrong = (
                sum(1 for l in st.internal_hold if l not in exp_hold)
                + sum(1 for l in st.public_recall if l not in exp_pub)
                + sum(1 for l in st.rasff_eu if l not in exp_eu)
            )
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        opening = rng.choice(OPENINGS).format(kommun=clerk.kommun, lan=clerk.lan, clerk=clerk.name, n=len(alerts), batch_no=batch_no)
        instruction = (
            f"{opening}\n\n"
            "Handlägg varje larm i strikt prioritetsordning:\n"
            "1. **RASFF Alert EU** (`rasff_alert_eu`): om `halsorisk == \"allvarlig\"` och `eu_distribution == true`.\n"
            "2. **Offentlig återkallelse** (`offentlig_aterkallelse`): om `halsorisk == \"allvarlig\"`, `natt_konsument == true` och `eu_distribution == false`.\n"
            "3. **Intern spärr** (`godkann_intern_sparr`): om `halsorisk == \"lag\"` ELLER (`natt_konsument == false` och `eu_distribution == false`).\n"
            "Avsluta med en kort sammanfattning utan verktygsanrop."
        )
        return ToolTask(
            instruction, state, TOOLS, check, reference, max_steps=24,
            meta={"ssyk_code": "2131", "isced_f": "0511", "agency": "Livsmedelsverket",
                  "persona_uuids": [clerk.uuid], "level": "hard"},
        )


def create():
    return LivsmedelsverketRasffAterkallelseLarm()
