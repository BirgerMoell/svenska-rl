"""Behörighetsrevision i svenskt IT-system (SSYK 3512/2512, ISCED-F 0612).

Grounded in `svenska-rl` security workflows (`excess permissions audit`) and
`naiss-se/swedish-personas-v3`.
Multi-turn ToolEnvironment: the IT security analyst inspects active user accounts and
the role-permission policy matrix, disables accounts of terminated staff (`inaktivera_konto`),
and revokes any permissions not allowed by an active user's role (`aterkalla_behorighet`).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from svrl.contract import Tool, ToolEnvironment, ToolError, ToolTask
from svrl.kontoret.personas import sample_persona, sample_personas

ROLE_POLICY = {
    "Ekonomi": ["fortnox_las", "fortnox_skriv"],
    "HR": ["hr_las", "hr_skriv"],
    "Sälj": ["crm_las", "crm_skriv"],
    "Support": ["crm_las", "ticket_skriv"],
    "IT-admin": ["fortnox_las", "crm_las", "infra_admin"],
}
ALL_PERMS = ["fortnox_las", "fortnox_skriv", "hr_las", "hr_skriv", "crm_las", "crm_skriv", "ticket_skriv", "infra_admin"]


@dataclass
class IamState:
    users: dict                                      # uid -> {"namn", "roll", "anstalld", "behorigheter": list, "aktiv": bool}
    revoked: set = field(default_factory=set)        # {(uid, perm)}
    disabled: set = field(default_factory=set)       # {uid}


def lista_anvandare(state: IamState):
    return [
        {
            "anvandar_id": uid,
            "namn": u["namn"],
            "roll": u["roll"],
            "anstallningsstatus": u["anstalld"],
            "konto_aktivt": u["aktiv"],
            "behorigheter": list(u["behorigheter"]),
        }
        for uid, u in state.users.items()
    ]


def lista_rollpolicy(state: IamState):
    return dict(ROLE_POLICY)


def aterkalla_behorighet(state: IamState, anvandar_id: str, behorighet: str):
    u = state.users.get(anvandar_id)
    if u is None:
        raise ToolError(f"användare {anvandar_id} finns inte")
    if behorighet not in u["behorigheter"]:
        raise ToolError(f"användare {anvandar_id} har inte behörigheten {behorighet}")
    u["behorigheter"].remove(behorighet)
    state.revoked.add((anvandar_id, behorighet))
    return {"status": "återkallad", "anvandar_id": anvandar_id, "behorighet": behorighet}


def inaktivera_konto(state: IamState, anvandar_id: str):
    u = state.users.get(anvandar_id)
    if u is None:
        raise ToolError(f"användare {anvandar_id} finns inte")
    if not u["aktiv"]:
        raise ToolError(f"konto {anvandar_id} är redan inaktivt")
    u["aktiv"] = False
    state.disabled.add(anvandar_id)
    return {"status": "inaktiverat", "anvandar_id": anvandar_id}


TOOLS = [
    Tool("lista_anvandare", "Listar användarkonton med roll, anställningsstatus, aktiv-flagga och tilldelade behörigheter.",
         {"type": "object", "properties": {}, "required": []}, lista_anvandare),
    Tool("lista_rollpolicy", "Listar tillåtna behörigheter per roll enligt principen om minsta privilegium.",
         {"type": "object", "properties": {}, "required": []}, lista_rollpolicy),
    Tool("aterkalla_behorighet", "Återkallar en specifik behörighet från ett aktivt användarkonto.",
         {"type": "object", "properties": {
             "anvandar_id": {"type": "string"},
             "behorighet": {"type": "string", "enum": ALL_PERMS},
         }, "required": ["anvandar_id", "behorighet"]}, aterkalla_behorighet, mutates=True),
    Tool("inaktivera_konto", "Inaktiverar ett användarkonto (t.ex. för en person som avslutat sin anställning).",
         {"type": "object", "properties": {"anvandar_id": {"type": "string"}}, "required": ["anvandar_id"]},
         inaktivera_konto, mutates=True),
]


class ItBehorighetRevision(ToolEnvironment):
    id = "it_behorighet_revision"

    def generate(self, rng):
        auditor = sample_persona(rng, split=self._split, ssyk_prefix=("251", "351"))
        n_users = rng.randint(4, 6)
        staff = sample_personas(rng, n_users, split=self._split, exclude_uuids={auditor.uuid})

        scenarios = ["terminated", "excess", "clean", "excess"] + rng.choices(
            ["clean", "excess", "terminated"], weights=[4, 4, 2], k=max(0, n_users - 4)
        )
        rng.shuffle(scenarios)

        users = {}
        expected_disabled = set()
        expected_revoked = set()

        for idx, (person, scen) in enumerate(zip(staff, scenarios), 1):
            uid = f"U{idx:02d}"
            role = rng.choice(list(ROLE_POLICY))
            allowed = list(ROLE_POLICY[role])
            perms = list(allowed)
            status = "aktiv"

            if scen == "terminated":
                status = "avslutad"
                expected_disabled.add(uid)
            elif scen == "excess":
                disallowed = [p for p in ALL_PERMS if p not in allowed]
                extra = rng.sample(disallowed, k=rng.randint(1, 2))
                perms.extend(extra)
                for p in extra:
                    expected_revoked.add((uid, p))
            rng.shuffle(perms)
            users[uid] = {
                "namn": person.name,
                "roll": role,
                "anstalld": status,
                "aktiv": True,
                "behorigheter": perms,
            }

        state = IamState(users=users)
        reference = [{"tool": "lista_anvandare", "arguments": {}}, {"tool": "lista_rollpolicy", "arguments": {}}]
        for uid in sorted(expected_disabled):
            reference.append({"tool": "inaktivera_konto", "arguments": {"anvandar_id": uid}})
        for uid, perm in sorted(expected_revoked):
            reference.append({"tool": "aterkalla_behorighet", "arguments": {"anvandar_id": uid, "behorighet": perm}})
        reference.append({"final": "Klart: avslutade konton är inaktiverade och överskjutande behörigheter återkallade."})

        def check(st: IamState, final: str):
            required = len(expected_disabled) + len(expected_revoked)
            correct = sum(1 for uid in expected_disabled if uid in st.disabled)
            wrong = sum(1 for uid in st.disabled if uid not in expected_disabled)
            correct += sum(1 for pair in expected_revoked if pair in st.revoked)
            wrong += sum(1 for pair in st.revoked if pair not in expected_revoked)
            score = max(0.0, (correct - wrong) / max(1, required))
            return {"reward": score, "score": score, "correct": correct, "wrong": wrong, "required": required}

        instruction = (
            f"Du arbetar som IT-säkerhetstekniker ({auditor.name}) i {auditor.kommun} ({auditor.lan}) och "
            "genomför kvartalets behörighetsrevision.\n"
            "1. Hämta användarlistan och rollpolicyn.\n"
            "2. För varje användare med `anstallningsstatus == 'avslutad'`: inaktivera kontot med `inaktivera_konto` "
            "(du behöver inte återkalla enskilda behörigheter på avslutade konton).\n"
            "3. För varje **aktivt anställd** användare (`anstallningsstatus == 'aktiv'`): återkalla med "
            "`aterkalla_behorighet` varje behörighet som INTE ingår i användarens roll enligt rollpolicyn. "
            "Återkalla inga tillåtna behörigheter.\n"
            "4. Avsluta med ett kort meddelande utan verktygsanrop när revisionen är klar."
        )
        return ToolTask(
            instruction,
            state,
            TOOLS,
            check,
            reference,
            max_steps=8 + 2 * n_users,
            meta={
                "ssyk_code": "3512",
                "isced_f": "0612",
                "persona_uuids": [auditor.uuid, *(p.uuid for p in staff)],
                "users": n_users,
            },
        )


def create():
    return ItBehorighetRevision()
