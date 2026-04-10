Simulation TFT Set 1 orientee donnees pour faire jouer 8 bots sur des parties completes, comparer des strategies heuristiques, puis brancher ensuite des agents RL sur un environnement deja jouable.

**Snapshot**
- Cible principale: Set 1, fenetre de lancement (`Patch 9.13`, sortie le `26 juin 2019`), avec quelques donnees d’archives croisees quand une seule source publique ne suffisait pas.
- Reference d’architecture prioritaire: `TFTMuZeroAgent`, surtout pour la separation `round loop / pool / player state / combat tick engine / carousel`.
- Le simulateur ne code pas de rendu 3D. Il simule la logique gameplay sur grille hex 2D avec ticks fixes de `25 ms` et actions differees.

**Ce qui est implemente**
- Boucle de partie 8 joueurs complete: economie, XP, level up, shop partage, pool partage, bench, board, eliminations, ghost boards.
- Carousel: generation des champions selon le rang du carousel, items attaches, ordre de pick par PV, reservation puis restitution du pool.
- Board Set 1 `3 x 7` par joueur, auto-placement plus TFT, positions hex, deplacement par pathfinding discret.
- Combat tick-based inspire de `TFTMuZeroAgent`: windup d’auto, cast delay, channels, interruptions par mort/CC.
- Sorts plus fidelement spatiaux: `line`, `radius`, `chain`, `global`, `transform`, buffs ciblant allies ou ennemis.
- Items: item bench, equip auto, combinaison automatique de composants, drop des items a la vente et aux upgrades, items de carousel et drops PvE.
- Traits mecaniques majeurs Set 1: `Assassin`, `Blademaster`, `Demon`, `Dragon`, `Elementalist`, `Exile`, `Glacial`, `Guardian`, `Gunslinger`, `Imperial`, `Knight`, `Noble`, `Phantom`, `Ranger`, `Robot`, `Shapeshifter`, `Sorcerer`, `Void`, `Wild`.
- Passifs / invocations deja branches: `Vayne` (`Silver Bolts`), `Elemental Golem`, `Elise Spiderlings`.
- Logger configurable via `config.yml` avec `DEBUG`, `ANALYTICS` ou `REPLAY`.

**Execution**
```bash
python3 -m src.mains --config config.yml
```

Options utiles:
```bash
python3 -m src.mains --config config.yml --games 10
python3 -m src.mains --config config.yml --games 1 --seed 42
```

Notes:
- Sans `--seed`, le lanceur choisit maintenant une seed aleatoire a chaque execution.
- Avec `--seed`, la serie reste reproductible.

**Structure**
- `data/set1/`: champions, traits, items, odds du shop, regles.
- `src/core/game.py`: boucle de partie, rounds, matchmaking, carousel, loot PvE.
- `src/core/combat.py`: moteur de combat tick-based.
- `src/core/shop.py`: shop partage et pool commun.
- `src/core/player.py`: etat joueur, achats, upgrades, equipement, board/bench/item bench.
- `src/core/carousel.py`: generation et resolution du shared draft.
- `src/models/agent.py`: classe abstraite de base pour tes futurs modeles.
- `src/models/baseline_agents.py`: bots heuristiques de bootstrap pour lancer des parties des maintenant.

**Sources principales**
- `TFTMuZeroAgent`: https://github.com/silverlight6/TFTMuZeroAgent/tree/main
- Patch `9.13`: https://leagueoflegends.fandom.com/wiki/V9.13
- Base stats Set 1: https://wiki.leagueoflegends.com/en-us/TFT:List_of_champions/Base_statistics/Set_1
- Set 1 champions / items / synergies: https://lolchess.gg/champions/set1/stats?hl=en
- Beta Set / traits / items / monsters / carousel: https://leagueoflegends.fandom.com/wiki/
- Pool sizes et odds du shop: https://magicgameworld.com/teamfight-tactics-champion-pool-size-and-draw-chances/

**Important**
- Le moteur est maintenant jouable de bout en bout hors RL.
- Quand une archive publique donne un comportement mais pas une table RNG complete, le code choisit une version deterministe explicite plutot qu’une probabilite inventee. C’est le cas surtout pour certaines recompenses PvE et pour `Pirate`, ou la valeur attendue est sourcée mais la distribution fine n’est pas publique de maniere fiable.
- L’etape suivante naturelle est de sortir un vrai environnement RL `reset/step`, avec observation publique/privee et action mask, sans refaire le moteur gameplay.
