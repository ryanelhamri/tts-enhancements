--[[ AUTO-ASSIGN (local patch) ]]--
-- Links every unlinked card to models on the table whose name matches the card,
-- the same way picking a model up does. Cards it can't match stay white for manual linking.

-- Name helpers use no Lua patterns: TTS's MoonSharp pattern engine throws
-- "pattern too complex" on ordinary model names (~80 chars), so everything here
-- walks the string byte by byte and only uses plain-text find.

local function aaIsHex6(str)
    if #str ~= 6 then return false end
    for i = 1, 6 do
        local b = str:byte(i)
        if not ((b >= 48 and b <= 57) or (b >= 65 and b <= 70) or (b >= 97 and b <= 102)) then return false end
    end
    return true
end

local function aaIsDigits(w, allowSlash)
    if #w == 0 then return false end
    for i = 1, #w do
        local b = w:byte(i)
        if not ((b >= 48 and b <= 57) or (allowSlash and b == 47)) then return false end
    end
    return true
end

-- lowercase words made of letters, digits, "/" and "+"; [rrggbb] and [-] colour tags are dropped
local function aaWords(s)
    s = tostring(s or "")
    local words, cur = {}, {}
    local i, n = 1, #s
    while i <= n do
        local skipTo = nil
        if s:byte(i) == 91 then -- "["
            local close = s:find("]", i, true)
            if close ~= nil then
                local inner = s:sub(i + 1, close - 1)
                if inner == "-" or aaIsHex6(inner) then skipTo = close + 1 end
            end
        end
        if skipTo ~= nil then
            i = skipTo
        else
            local b = s:byte(i)
            if b >= 65 and b <= 90 then b = b + 32 end
            if (b >= 48 and b <= 57) or (b >= 97 and b <= 122) or b == 47 or b == 43 then
                cur[#cur + 1] = string.char(b)
            elseif #cur > 0 then
                words[#words + 1] = table.concat(cur)
                cur = {}
            end
            i = i + 1
        end
    end
    if #cur > 0 then words[#words + 1] = table.concat(cur) end
    return words
end

local function aaNormName(s)
    local words = aaWords(s)
    -- "1/1 Hellion" (wounds prefix on spawned models)
    if #words > 1 and words[1]:find("/", 1, true) ~= nil and aaIsDigits(words[1], true) then table.remove(words, 1) end
    -- "2x Hellion" (count prefix)
    if #words > 1 and #words[1] > 1 and words[1]:sub(-1) == "x" and aaIsDigits(words[1]:sub(1, -2), false) then table.remove(words, 1) end
    return table.concat(words, " ")
end

-- "hellion w/ splinter pods" -> "hellion", "hellion 4" -> "hellion"
local function aaBaseName(name)
    local out, start, n = {}, 1, #name
    while start <= n do
        local sp = name:find(" ", start, true)
        local w = (sp == nil) and name:sub(start) or name:sub(start, sp - 1)
        if w == "with" or w:sub(1, 2) == "w/" then break end
        if w ~= "" then out[#out + 1] = w end
        if sp == nil then break end
        start = sp + 1
    end
    if #out > 1 and aaIsDigits(out[#out], false) then table.remove(out) end
    -- plural -> singular on the last word ("scourges" -> "scourge"), leaving -ss/-us/-is/-os alone
    local last = out[#out]
    if last ~= nil and #last > 4 and (last:sub(-4) == "ches" or last:sub(-4) == "shes" or last:sub(-3) == "xes") then
        out[#out] = last:sub(1, -3)   -- "wyches" -> "wych"
    elseif last ~= nil and #last > 3 and last:sub(-1) == "s" then
        local two = last:sub(-2)
        if two ~= "ss" and two ~= "us" and two ~= "is" and two ~= "os" then out[#out] = last:sub(1, -2) end
    end
    return table.concat(out, " ")
end

local function aaIsModelObject(obj)
    local internal = tostring(obj.name or "")
    return internal:find("Custom_Model", 1, true) ~= nil
        or internal:find("Custom_Assetbundle", 1, true) ~= nil
        or internal:find("Figurine", 1, true) ~= nil
end

local function aaSingular(w)
    if #w > 4 and (w:sub(-4) == "ches" or w:sub(-4) == "shes" or w:sub(-3) == "xes") then return w:sub(1, -3) end
    if #w > 3 and w:sub(-1) == "s" then
        local two = w:sub(-2)
        if two ~= "ss" and two ~= "us" and two ~= "is" and two ~= "os" then return w:sub(1, -2) end
    end
    return w
end

local function aaRole(baseName)
    local last, start = baseName, 1
    while true do
        local sp = baseName:find(" ", start, true)
        if sp == nil then break end
        last = baseName:sub(sp + 1)
        start = sp + 1
    end
    return aaSingular(last)
end

-- set of meaningful words in a normalised name ("w/", "+", "with" and 1-2 letter words ignored)
local function aaWordSet(name, into)
    local set, start, n = into or {}, 1, #name
    while start <= n do
        local sp = name:find(" ", start, true)
        local w = (sp == nil) and name:sub(start) or name:sub(start, sp - 1)
        if w:sub(1, 2) == "w/" then w = w:sub(3) end
        if #w > 2 and w ~= "with" and w ~= "and" then set[aaSingular(w)] = true end
        if sp == nil then break end
        start = sp + 1
    end
    return set
end

-- how many of the card's weapon words appear in the candidate model's name
local function aaWeaponScore(cand, weaponWords)
    local score = 0
    for w, _ in pairs(weaponWords) do
        if cand.words[w] then score = score + 1 end
    end
    return score
end

-- a weapon profile = model name + its weapons; the same profile gets the same model in every squad
local function aaProfileKey(model)
    local names = {}
    for _, weapon in ipairs(model.weapons or {}) do
        names[#names + 1] = aaNormName(weapon.name)
    end
    table.sort(names)
    return aaNormName(model.name) .. "|" .. table.concat(names, ",")
end

function autoAssignModels()
    if army == nil then
        broadcastToAll("Load an army into Yellowscribe first.", ERROR_RED)
        return
    end

    -- collect candidate models on the table once, in a stable order
    local candidates = {}
    for _, obj in ipairs(getAllObjects()) do
        if obj ~= self and obj.getGUID() ~= YELLOW_STORAGE_GUID and aaIsModelObject(obj) then
            local n = aaNormName(obj.getName())
            if n ~= "" then
                local bounds = obj.getBoundsNormalized()
                local size = bounds and bounds.size
                local footprint = size and math.max(size.x or 0, size.z or 0) or 0
                local b = aaBaseName(n)
                table.insert(candidates, {
                    obj = obj, guid = obj.getGUID(), name = n, base = b, role = aaRole(b), words = aaWordSet(n),
                    sizeClass = math.floor(footprint * 4 + 0.5)   -- quarter-inch steps: bigger = newer, bigger base
                })
            end
        end
    end
    table.sort(candidates, function (a, b)
        if a.name ~= b.name then return a.name < b.name end
        return a.guid < b.guid
    end)

    local linked, alreadyLinked, total, reused, unmatched = 0, 0, 0, 0, {}

    -- profiles already linked (by hand or an earlier run) set the model for that profile everywhere
    local chosenByProfile = {}
    for _, unit in pairs(army) do
        for _, model in pairs(unit.models.models) do
            if model.associatedModels ~= nil and #model.associatedModels > 0 then
                local key = aaProfileKey(model)
                if chosenByProfile[key] == nil then
                    chosenByProfile[key] = {
                        data = clone(model.associatedModels[1]),
                        bounds = model.associatedModelBounds,
                        name = aaNormName(model.associatedModels[1].Nickname)
                    }
                end
            end
        end
    end

    for unitID, unit in pairs(army) do
        -- each card (weapon profile) gets ONE model; within a unit, prefer looks no other card uses yet
        local usedLooks = {}
        local unitRoles = {}
        for _, model in pairs(unit.models.models) do
            unitRoles[aaRole(aaBaseName(aaNormName(model.name)))] = true
        end
        for _, model in pairs(unit.models.models) do
            if model.associatedModels ~= nil then
                for _, data in ipairs(model.associatedModels) do usedLooks[aaNormName(data.Nickname)] = true end
            end
        end

        for modelID, model in pairs(unit.models.models) do
            total = total + 1
            if model.associatedModels ~= nil and #model.associatedModels > 0 then
                alreadyLinked = alreadyLinked + 1
            elseif chosenByProfile[aaProfileKey(model)] ~= nil then
                -- same weapon profile as a card already linked elsewhere: use the identical model
                local chosen = chosenByProfile[aaProfileKey(model)]
                model.associatedModels = { clone(chosen.data) }
                model.associatedModelBounds = chosen.bounds
                usedLooks[chosen.name] = true
                self.UI.setAttribute(tostring(unitID) .. "|" .. tostring(modelID), "color", "#33ff33")
                linked = linked + 1
                reused = reused + 1
            else
                local want = aaNormName(model.name)
                local wantBase = aaBaseName(want)
                local suffix = " " .. wantBase
                local prefix = want .. " "
                local myRole = aaRole(wantBase)

                -- one pool of related models: exact name, "<name> w/ ...", other loadouts, "<something> <name>"
                local pool = {}
                for _, c in ipairs(candidates) do
                    local closeness = nil
                    if c.name == want then closeness = 3
                    elseif c.base == want then closeness = 2
                    elseif c.base == wantBase then closeness = 1
                    elseif #c.base > #prefix and c.base:sub(1, #prefix) == prefix then closeness = 1   -- "mandrake warrior" for "mandrake"
                    elseif #c.base > #suffix and c.base:sub(-#suffix) == suffix then closeness = 0
                    end
                    if closeness ~= nil then table.insert(pool, { c = c, closeness = closeness }) end
                end

                if #pool > 0 then
                    local weaponWords = {}
                    for _, weapon in ipairs(model.weapons or {}) do
                        aaWordSet(aaNormName(weapon.name), weaponWords)
                    end

                    -- not another card's role (Nightfiend, Hekatrix...) > weapons named in the model
                    -- > bigger model > closer name > a look no other card in this unit uses
                    local pick, bestScore = nil, -1
                    for _, entry in ipairs(pool) do
                        local c = entry.c
                        local otherRole = (c.role ~= myRole) and unitRoles[c.role] == true
                        local score = (otherRole and 0 or 100000)
                                    + aaWeaponScore(c, weaponWords) * 1000
                                    + math.min(c.sizeClass, 90) * 10
                                    + entry.closeness * 2
                                    + (usedLooks[c.name] and 0 or 1)
                        if score > bestScore then pick, bestScore = c, score end
                    end
                    usedLooks[pick.name] = true

                    local data = pick.obj.getData()
                    data.States = nil
                    model.associatedModels = { data }
                    model.associatedModelBounds = pick.obj.getBoundsNormalized()
                    chosenByProfile[aaProfileKey(model)] = { data = clone(data), bounds = model.associatedModelBounds, name = pick.name }
                    pick.obj.highlightOn({ r = 51/255, g = 1, b = 51/255 }, 2)
                    self.UI.setAttribute(tostring(unitID) .. "|" .. tostring(modelID), "color", "#33ff33")
                    linked = linked + 1
                else
                    local unitName = (unit.decorativeName ~= nil and unit.decorativeName ~= "") and unit.decorativeName or unit.name
                    table.insert(unmatched, tostring(unitName) .. ": " .. tostring(model.name))
                end
            end
        end
    end

    broadcastToAll(string.format("Auto-assign: linked %d card(s) (%d matching another squad), %d already linked, %d of %d left to do by hand.",
        linked, reused, alreadyLinked, #unmatched, total), { r = 51/255, g = 1, b = 51/255 })
    if #unmatched > 0 then
        broadcastToAll("No matching model on the table for: " .. table.concat(unmatched, "; "), ERROR_RED)
    end
end

local AUTO_ASSIGN_BUTTON = {
    label="Auto-assign",
    click_function="autoAssignModels",
    function_owner=self,
    position={1.5,1,12.5},
    rotation={180,0,180},
    height=650,
    width=2750,
    scale={1.5,1.5,1.5},
    font_size=270,
    font_style = "Bold",
    font_color={0,0,0},
    color={0.2,1,0.2}
}

function showAssociatedModel(_,_, button)
