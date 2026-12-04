# Journalföring och sjuksköterskeeskalering i hemtjänst (`hemtjanst_journal_triage`)

- **SSYK**: `5321` (Undersköterskor, hemtjänst, hemsjukvård och äldreboende) / **ISCED-F**: `0921` (Care of the elderly and of disabled adults)
- **Interaktion**: `tool_episode` (flerstegs verktygsanrop, bedöms på slutligt systemtillstånd)
- **Datakälla**: Syntetisk procedurgenerator grundad i `naiss-se/swedish-personas-v3` (`task_catalogue` `5321-03`).

Journalför utförda hemtjänstbesök med rätt insatskod och eskalera endast kliniska avvikelser (fall, låg SpO2, feber eller missat läkemedel) till kommunens sjuksköterska.
