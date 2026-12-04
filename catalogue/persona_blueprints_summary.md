# Svenska RL — Persona-Grounded Environment Blueprints

Mined **2947** verifiable candidate environments from `naiss-se/swedish-personas-v3` (`task_catalogue`).

## Breakdown by Computer-Based Mode
- `delvis`: 1744
- `helt`: 1203

## Breakdown by Verifiable Archetype
- `typed_calculation_decision`: 1382
- `tool_workflow`: 965
- `persona_intake_triage`: 372
- `editorial_contract`: 228

## Top 15 UNESCO ISCED-F Fields Covered
| ISCED-F Field | Candidate Blueprints |
|---|---:|
| 0413 Management and administration | 448 |
| 0415 Secretarial and office work | 307 |
| 0732 Building and civil engineering | 210 |
| 0729 Manufacturing and processing | 194 |
| 1041 Transport services | 119 |
| 0913 Nursing and midwifery | 107 |
| 1013 Hotel, restaurants and catering | 107 |
| 0416 Wholesale and retail sales | 104 |
| 0421 Law | 104 |
| 0111 Education science | 91 |
| 0613 Software and applications development and analysis | 88 |
| 0715 Mechanics and metal trades | 77 |
| 0714 Electronics and automation | 65 |
| 0612 Database and network design and administration | 63 |
| 0411 Accounting and taxation | 62 |

## Top 25 Priority Blueprints (SCB Workforce × ISCED-F Gap × Computer-Based)
| Rank | Task ID | SSYK | Occupation | ISCED-F | Archetype | SCB Personas | Task |
|---:|---|---|---|---|---|---:|---|
| 1 | `5321-03` | `5321` | Undersköterskor, hemtjänst, hemsjukvård och äldreboende | `0921` | `persona_intake_triage` | 1348 | Dokumenterar utförda insatser och observationer av brukarens hälsotillstånd i digitala journalsystem. |
| 2 | `2341-04` | `2341` | Grundskollärare | `0113` | `typed_calculation_decision` | 1062 | Sätta betyg och skriva omdömen för eleverna baserat på uppnådda mål. |
| 3 | `2341-10` | `2341` | Grundskollärare | `0113` | `typed_calculation_decision` | 1062 | Administrera närvaro och dokumentera händelser i elevens skolgång. |
| 4 | `5223-04` | `5223` | Butikssäljare, fackhandel | `0416` | `tool_workflow` | 1212 | Beställer nya varor från leverantörer baserat på lagersaldon och försäljningsstatistik. |
| 5 | `5223-08` | `5223` | Butikssäljare, fackhandel | `0416` | `typed_calculation_decision` | 1212 | Erbjuder och administrerar finansieringslösningar eller hyresavtal för dyrare inköp till kunden. |
| 6 | `5223-10` | `5223` | Butikssäljare, fackhandel | `0416` | `tool_workflow` | 1212 | Uppdaterar produktinformation och priser i butikens digitala kanaler eller e-handel. |
| 7 | `4322-06` | `4322` | Lager- och terminalpersonal | `1041` | `tool_workflow` | 1122 | Registrerar lagerförflyttningar och uppdaterar lagersaldon i systemet. |
| 8 | `4322-09` | `4322` | Lager- och terminalpersonal | `1041` | `typed_calculation_decision` | 1122 | Hanterar export- och importdokumentation för internationella transporter. |
| 9 | `4322-10` | `4322` | Lager- och terminalpersonal | `1041` | `tool_workflow` | 1122 | Bevakar leveranser och kommunicerar med transportörer gällande ankomsttider. |
| 10 | `5222-03` | `5222` | Butikssäljare, dagligvaror | `0416` | `tool_workflow` | 1169 | Beställa varor via datoriserade system för att säkerställa rätt lagernivåer i butiken. |
| 11 | `5330-05` | `5330` | Vårdbiträden | `0913` | `persona_intake_triage` | 976 | Dokumenterar utförda insatser, observationer och händelser i brukarens journal. |
| 12 | `5311-10` | `5311` | Barnskötare | `0922` | `tool_workflow` | 973 | Administrera närvaro och frånvaro för barnen i verksamheten. |
| 13 | `5342-07` | `5342` | Vårdare, boendestödjare | `0921` | `persona_intake_triage` | 922 | Dokumenterar utförda insatser och observationer i brukarens journal. |
| 14 | `9111-08` | `9111` | Städare | `1011` | `tool_workflow` | 1131 | Rapporterar utfört arbete, tidsredovisning och behov av material i digitala system. |
| 15 | `5321-08` | `5321` | Undersköterskor, hemtjänst, hemsjukvård och äldreboende | `0921` | `persona_intake_triage` | 1348 | Planerar och förbereder dagliga rutiner och material utifrån gällande genomförandeplaner. |
| 16 | `5321-10` | `5321` | Undersköterskor, hemtjänst, hemsjukvård och äldreboende | `0921` | `persona_intake_triage` | 1348 | Kommunicerar och samverkar med anhöriga, läkare och andra professionella kring brukarens vårdbehov. |
| 17 | `3322-03` | `3322` | Företagssäljare | `0416` | `tool_workflow` | 903 | Utarbeta kundspecifika offerter och lösningsförslag baserat på kundens behov. |
| 18 | `3322-05` | `3322` | Företagssäljare | `0416` | `tool_workflow` | 903 | Hantera och registrera inkommande beställningar i företagets affärssystem. |
| 19 | `3322-07` | `3322` | Företagssäljare | `0416` | `tool_workflow` | 903 | Dokumentera kundinteraktioner och uppdatera kundregister enligt gällande GDPR-regler. |
| 20 | `3322-08` | `3322` | Företagssäljare | `0416` | `typed_calculation_decision` | 903 | Analysera försäljningsstatistik och följa upp budgetmål mot faktiskt utfall. |
| 21 | `2512-01` | `2512` | Mjukvaru- och systemutvecklare m.fl. | `0613` | `typed_calculation_decision` | 1159 | Skriver och implementerar källkod för nya funktioner i mjukvarusystem för kund eller intern verksamhet. |
| 22 | `2512-03` | `2512` | Mjukvaru- och systemutvecklare m.fl. | `0613` | `typed_calculation_decision` | 1159 | Utvecklar och underhåller API:er för integration mellan olika system och applikationer. |
| 23 | `2512-04` | `2512` | Mjukvaru- och systemutvecklare m.fl. | `0613` | `typed_calculation_decision` | 1159 | Identifierar och åtgärdar buggar samt optimerar prestanda i befintlig programvara. |
| 24 | `2512-05` | `2512` | Mjukvaru- och systemutvecklare m.fl. | `0613` | `typed_calculation_decision` | 1159 | Genomför enhetstester och automatiserade tester för att säkerställa systemets kvalitet och stabilitet. |
| 25 | `2512-06` | `2512` | Mjukvaru- och systemutvecklare m.fl. | `0613` | `tool_workflow` | 1159 | Konfigurerar och hanterar CI/CD-pipelines för automatiserad driftsättning av mjukvara till olika miljöer. |
