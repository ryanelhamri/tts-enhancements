        for _,modelData in ipairs(army[unitID].models.models[modelID].associatedModels) do
            getObjectFromGUID(modelData.GUID).highlightOff()
        end
