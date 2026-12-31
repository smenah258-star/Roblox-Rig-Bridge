--!strict
-- Editable impact preset. Durations and delays in seconds, distances in studs.
-- Each row becomes a regular, disabled ParticleEmitter under a single Attachment.
return {
	{name="Fire", texture="fire_main", count=135, delay=0, life={.23,.47}, speed={5,12},
		spread=220, acceleration=3, drag=5, glow=.72,
		color={{0,1,.86,.32},{.25,1,.45,.06},{.63,1,.19,.02},{1,.33,.04,.015}},
		alpha={{0,0,0},{.55,.1,.09},{1,1,0}}, size={{0,.58,.15},{.27,1.5,.33},{1,.82,.3}}},
	{name="Smoke", texture="smoke_main", count=65, delay=2/30, life={.65,1.14}, speed={3.8,9},
		spread=197, acceleration=5, drag=4.4, glow=0,
		color={{0,.88,.38,.11},{.24,.32,.28,.25},{.57,.38,.36,.36},{1,.64,.65,.68}},
		alpha={{0,.9,0},{.27,.13,.07},{.58,.52,.11},{1,1,0}}, size={{0,.15,.09},{.22,1.3,.48},{1,2.65,.92}}},
	{name="Sparks", texture="sparkles_main", count=210, delay=0, life={.2,.79}, speed={6,23},
		spread=210, acceleration=-27, drag=2.6, glow=.95,
		color={{0,1,1,.71},{.52,1,.61,.12},{1,1,.27,0}},
		alpha={{0,0,0},{.75,.03,.02},{1,1,0}}, size={{0,.22,.06},{1,.054,.02}}},
	{name="Flash", texture="smoke_main", count=1, delay=0, life={.19,.19}, speed={0,0},
		spread=0, acceleration=0, drag=0, glow=1,
		color={{0,1,.97,.54},{1,1,.54,.04}},
		alpha={{0,0,0},{.25,.2,0},{1,1,0}}, size={{0,3.25,0},{1,5,0}}},
}
