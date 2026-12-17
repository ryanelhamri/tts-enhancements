        weapons = table.concat(map(unit.weapons, |weapon| interpolate((edition == "10e" or edition == "11e") and WEAPON_ENTRY_TEMPLATE_10E or WEAPON_ENTRY_TEMPLATE_9E, weapon)), ",\n\t\t"),
