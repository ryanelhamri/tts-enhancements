        local assoc = army[unitID].models.models[modelID].associatedModels
        if assoc ~= nil then
            for _,modelData in ipairs(assoc) do
                local obj = getObjectFromGUID(modelData.GUID)
                if obj ~= nil then obj.highlightOff() end
            end
        end
