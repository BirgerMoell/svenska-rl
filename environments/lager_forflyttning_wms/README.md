# FEFO-plock och restnotering i WMS (`lager_forflyttning_wms`)

- **SSYK**: `4322` (Lager- och terminalpersonal) / **ISCED-F**: `1041` (Transport services)
- **Interaktion**: `tool_episode` (flerstegs verktygsanrop, bedöms på slutligt systemtillstånd)
- **Datakälla**: Syntetisk procedurgenerator grundad i `naiss-se/swedish-personas-v3` (`task_catalogue` `4322-06`).

Plockar kundordrar enligt FEFO (First Expired, First Out), hoppar över utgångna partier och restnoterar ordrar utan tillräckligt giltigt saldo.
