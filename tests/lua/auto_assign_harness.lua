-- Runs the yellowscribe-auto-assign Lua outside TTS, with TTS's API stubbed out.
-- Usage: lua auto_assign_harness.lua path/to/yellowscribe-auto-assign/01.replace.lua

local f = assert(io.open(arg[1], "r"))
local source = f:read("*a")
f:close()
-- the replace text ends with the anchor line it is inserted before; drop that line
local anchorAt = source:find("function showAssociatedModel", 1, true)
assert(anchorAt, "anchor line not found")
source = source:sub(1, anchorAt - 1)

-- globals the Yellow Machine script provides
YELLOW_STORAGE_GUID = "43ecc1"
ERROR_RED = { 1, 0.25, 0.25 }
function clone(orig)
    if type(orig) ~= "table" then return orig end
    local copy = {}
    for k, v in pairs(orig) do copy[clone(k)] = clone(v) end
    return copy
end

local broadcasts, cardColors, objects = {}, {}, {}
function broadcastToAll(msg) broadcasts[#broadcasts + 1] = msg end
function getAllObjects() return objects end
self = { UI = { setAttribute = function(id, attr, value) cardColors[id] = value end } }

local chunk = assert((load or loadstring)(source, "=auto-assign"))
chunk()
assert(type(autoAssignModels) == "function", "autoAssignModels is not defined")

local guidCounter = 0
local function reset()
    for i = #objects, 1, -1 do objects[i] = nil end
    for i = #broadcasts, 1, -1 do broadcasts[i] = nil end
    for k in pairs(cardColors) do cardColors[k] = nil end
    army = nil
end

local function put(nickname, size, internal)
    guidCounter = guidCounter + 1
    local guid = string.format("g%05d", guidCounter)
    local obj = { name = internal or "Custom_Model" }
    obj.getGUID = function() return guid end
    obj.getName = function() return nickname end
    obj.getData = function() return { GUID = guid, Nickname = nickname, States = { ["2"] = {} } } end
    obj.getBoundsNormalized = function() return { size = { x = size or 1, y = 1, z = size or 1 } } end
    obj.highlightOn = function() end
    objects[#objects + 1] = obj
    return obj
end

local function card(name, ...)
    local weapons = {}
    for _, w in ipairs({ ... }) do weapons[#weapons + 1] = { name = w, number = 1 } end
    return { name = name, number = 1, weapons = weapons, abilities = {} }
end

local function unit(name, cards) return { name = name, models = { models = cards } } end

local function linked(model)
    assert(model.associatedModels and #model.associatedModels == 1, "expected exactly one linked model")
    return model.associatedModels[1]
end

local function expectName(model, want, label)
    local got = linked(model).Nickname
    if got ~= want then error(label .. ": expected '" .. want .. "', got '" .. tostring(got) .. "'", 2) end
end

local scenarios = {}

scenarios["one model per weapon profile; champion stays on its own card"] = function()
    put("Wych w/ Splinter Pistol + Hydra Gauntlets")
    put("Wych w/ Hydra Gauntlets")
    put("Wych w/ Splinter Pistol + Razorflails")
    put("Wych Hekatrix w/ Blast Pistol + Agoniser")
    put("Wych Hekatrix w/ Splinter Pistol + Hekatarii Blade")
    put("Wych 1")
    put("Wych", 1, "CardCustom") -- a datasheet card, never a model
    local hydra = card("Wych", "Hydra gauntlets", "Splinter pistol")
    local flails = card("Wych", "Razorflails", "Splinter pistol")
    local hekatrix = card("Hekatrix", "Agoniser", "Blast pistol")
    army = { u1 = unit("Wyches", { m1 = hydra, m2 = flails, m3 = hekatrix }) }
    autoAssignModels()
    expectName(hydra, "Wych w/ Splinter Pistol + Hydra Gauntlets", "hydra card")
    expectName(flails, "Wych w/ Splinter Pistol + Razorflails", "razorflail card")
    expectName(hekatrix, "Wych Hekatrix w/ Blast Pistol + Agoniser", "hekatrix card")
    assert(linked(hydra).States == nil, "States should be stripped")
    assert(cardColors["u1|m1"] == "#33ff33", "a linked card should turn green")
end

scenarios["bigger, newer sculpt wins; leader stays on its card"] = function()
    put("Mandrake", 0.9, "Custom_Assetbundle")
    put("Mandrake Warrior", 1.3)
    put("Mandrake Nightfiend", 1.3)
    local mandrake = card("Mandrake", "Baleblast", "Glimmersteel blade")
    local nightfiend = card("Nightfiend", "Baleblast", "Glimmersteel blade")
    army = { u1 = unit("Mandrakes", { m1 = mandrake, m2 = nightfiend }) }
    autoAssignModels()
    expectName(mandrake, "Mandrake Warrior", "mandrake card")
    expectName(nightfiend, "Mandrake Nightfiend", "nightfiend card")
end

scenarios["same profile in another squad follows a hand-linked choice"] = function()
    put("Wych w/ Splinter Pistol + Hydra Gauntlets")
    local handPicked = card("Wych", "Hydra gauntlets", "Splinter pistol")
    handPicked.associatedModels = { { GUID = "manual1", Nickname = "Wych w/ Razorflails" } }
    handPicked.associatedModelBounds = { size = { x = 1, y = 1, z = 1 } }
    local other = card("Wych", "Hydra gauntlets", "Splinter pistol")
    army = { a = unit("Wyches", { m1 = handPicked }), b = unit("Wyches", { m1 = other }) }
    autoAssignModels()
    assert(linked(other).GUID == "manual1", "expected the hand-linked model, got " .. tostring(linked(other).GUID))
    assert(linked(handPicked).GUID == "manual1", "a hand-linked card must not change")
end

scenarios["same profile in two squads gets the identical model"] = function()
    put("Wych w/ Splinter Pistol + Hydra Gauntlets")
    put("Wych w/ Splinter Pistol + Hydra Gauntlets")
    local a = card("Wych", "Hydra gauntlets", "Splinter pistol")
    local b = card("Wych", "Hydra gauntlets", "Splinter pistol")
    army = { a = unit("Wyches", { m1 = a }), b = unit("Wyches", { m1 = b }) }
    autoAssignModels()
    assert(linked(a).GUID == linked(b).GUID, "the squads got different models")
    assert(broadcasts[1]:find("1 matching another squad", 1, true), broadcasts[1])
end

scenarios["plural model names match singular cards"] = function()
    put("Scourges")
    local scourge = card("Scourge", "Dark lance")
    army = { u1 = unit("Scourges", { m1 = scourge }) }
    autoAssignModels()
    expectName(scourge, "Scourges", "scourge card")
end

scenarios["no match leaves the card for hand linking and says so"] = function()
    put("Archon", 1, "CardCustom")
    local archon = card("Archon", "Huskblade")
    army = { u1 = unit("Archon", { m1 = archon }) }
    autoAssignModels()
    assert(archon.associatedModels == nil, "the card should stay unlinked")
    assert(broadcasts[2] and broadcasts[2]:find("Archon: Archon", 1, true), tostring(broadcasts[2]))
end

scenarios["very long names are handled"] = function()
    put("Kabalite Sybariite w/ Splinter Pistol + Power Sword + Phantasm Granade Launcher " .. string.rep("x", 300))
    local c = card("Kabalite Sybariite", "Power sword")
    army = { u1 = unit("Kabalite Warriors", { m1 = c }) }
    autoAssignModels()
    assert(c.associatedModels ~= nil, "long-named model should still match")
end

local names = {}
for name in pairs(scenarios) do names[#names + 1] = name end
table.sort(names)
local failed = 0
for _, name in ipairs(names) do
    reset()
    local ok, err = pcall(scenarios[name])
    if ok then
        print("ok   " .. name)
    else
        failed = failed + 1
        print("FAIL " .. name .. "\n     " .. tostring(err))
    end
end
if failed > 0 then os.exit(1) end
print(#names .. " scenarios passed")
