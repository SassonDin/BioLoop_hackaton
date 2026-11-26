# District heating
## Eligibility
Nearby buildings with heat demand or district network; suitable climate and temperature.
Use actual network/load data where possible, otherwise population and heating degree days proxy.
## Sizing and heat
Monthly delivered heat = min(available heat, building demand, network capacity). Require temperature match or explicit heat pump with COP and power cost.
## Economics
Heat tariff × delivered MWh. Include network retrofit, pipes, exchangers, heat pump, pumps and maintenance. No year-round space heating assumption.
## Output and validation
Return eligible/ineligible/unknown, reasons, source records, estimated CAPEX/OPEX/revenue/payback, production with units, monthly heat and annual heat fraction. Use configuration defaults only with explicit estimated label. Missing essential data yields unknown or conditional result, not fabricated feasibility. Test zero resource, missing data, insufficient temperature, out-of-range distance, heat-limited and resource-limited cases. Apply shared thermal and economic models.
