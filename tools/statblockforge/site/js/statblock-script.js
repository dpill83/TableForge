var data;
var PAGE_TITLE_SUFFIX = " - Statblock Forge";

var mon = {
    name: "Monster",
    size: "medium",
    type: "humanoid",
    tag: "",
    alignment: "any alignment",
    hitDice: 5,
    armorName: "none",
    shieldBonus: 0,
    natArmorBonus: 3,
    otherArmorDesc: "10 (armor)",
    speed: 30,
    burrowSpeed: 0,
    climbSpeed: 0,
    flySpeed: 0,
    hover: false,
    swimSpeed: 0,
    customHP: false,
    customSpeed: false,
    hpText: "4 (1d8)",
    speedDesc: "30 ft.",
    strPoints: 10,
    dexPoints: 10,
    conPoints: 10,
    intPoints: 10,
    wisPoints: 10,
    chaPoints: 10,
    blindsight: 0,
    blind: false,
    darkvision: 0,
    tremorsense: 0,
    truesight: 0,
    telepathy: 0,
    cr: 1,
    customCr: "",
    customProf: 2,
    initiativeBonus: null,
    isLegendary: false,
    legendariesDescription: "",
    isLair: false,
    lairDescription: "",
    lairDescriptionEnd: "",
    isMythic: false,
    mythicDescription: "",
    isRegional: false,
    regionalDescription: "",
    regionalDescriptionEnd: "",
    properties: [],
    abilities: [],
    actions: [],
    bonusActions: [],
    reactions: [],
    legendaries: [],
    mythics: [],
    lairs: [],
    regionals: [],
    sthrows: [],
    skills: [],
    damagetypes: [],
    specialdamage: [],
    conditions: [],
    languages: [],
    understandsBut: "",
    shortName: "",
    pluralName: "",
    doubleColumns: false,
    separationPoint: 1
};

const LEGACY_MARKDOWN = false
const V3_MARKDOWN = true
const LEGENDARY = "LEGENDARY"
const MYTHIC = "MYTHIC"
const REGIONAL = "REGIONAL"
const LAIR = "LAIR"

// Save function
var TrySaveFile = () => {
    SavedData.SaveToFile();
}

// Upload file function
var LoadFilePrompt = () => {
    $("#file-upload").click();
}

// Load function
var TryLoadFile = () => {
    SavedData.RetrieveFromFile();
}

var OpenPasteJsonModal = () => {
    let errorEl = document.getElementById("paste-json-error");
    if (errorEl) {
        errorEl.textContent = "";
        errorEl.style.display = "none";
    }
    $("#paste-json-modal").modal("show");
}

var TryLoadFromPaste = () => {
    let textarea = document.getElementById("paste-json-input");
    let errorEl = document.getElementById("paste-json-error");
    if (!textarea) return;
    try {
        SavedData.LoadFromText(textarea.value);
        if (errorEl) {
            errorEl.textContent = "";
            errorEl.style.display = "none";
        }
        $("#paste-json-modal").modal("hide");
    } catch (e) {
        if (errorEl) {
            errorEl.textContent = e.message || "Invalid JSON.";
            errorEl.style.display = "";
        }
    }
}

// Print function
function TryPrint() {
    let printWindow = window.open();
    printWindow.document.write('<html><head><meta charset="utf-8"/><title>' + StringFunctions.RemoveHtmlTags(String(mon.name)) + '</title><link rel="shortcut icon" type="image/x-icon" href="./dndimages/favicon.ico" /><link rel="stylesheet" type="text/css" href="css/statblock-style.css"><link rel="stylesheet" type="text/css" href="css/libre-baskerville.css"><link rel="stylesheet" type="text/css" href="css/noto-sans.css"></head><body><div id="print-block" class="content">');
    printWindow.document.write($("#stat-block-wrapper").html());
    printWindow.document.write('</div></body></html>');
}

// View as image function
function TryImage() {
    domtoimage.toBlob(document.getElementById("stat-block"))
        .then(function (blob) {
            window.saveAs(blob, mon.name.toLowerCase() + ".png");
        });
}

// True after the user nudges << / >>; cleared on load, preset, or Reset Columns.
var separationPointManual = false;

// Update the main stat block from form variables
function UpdateBlockFromVariables(moveSeparationPoint) {
    let prevColumns = mon.doubleColumns;
    let previousScores = [mon.strPoints, mon.dexPoints, mon.conPoints, mon.intPoints, mon.wisPoints, mon.chaPoints, mon.customProf];
    GetVariablesFunctions.GetAllVariables();
    let currentScores = [mon.strPoints, mon.dexPoints, mon.conPoints, mon.intPoints, mon.wisPoints, mon.chaPoints, mon.customProf];
    // Compare numerically: presets store numbers, form inputs return strings ("24" vs 24).
    let scoreChanged = (a, b) => {
        let x = Number(a), y = Number(b);
        return !(x === y || (isNaN(x) && isNaN(y)));
    };
    if (previousScores.some((value, index) => scoreChanged(value, currentScores[index]))) {
        mon.sourceSaveBonuses = {};
        mon.sourceSkillBonuses = {};
        mon.sourcePassivePerception = null;
        mon.initiativeBonus = null;
        $("#initiative-bonus-input").val("");
    }

    if (moveSeparationPoint !== undefined && moveSeparationPoint !== 0)
        separationPointManual = true;
    else if (mon.doubleColumns !== prevColumns && !separationPointManual)
        mon.separationPoint = null;

    UpdateStatblock(moveSeparationPoint);
    updateAddButtonVisibility();
}

// Rebalance columns: clear a fixed separationPoint (e.g. legacy :1) and auto-split.
function ResetSeparationPoint() {
    GetVariablesFunctions.GetAllVariables();
    mon.separationPoint = null;
    separationPointManual = false;
    UpdateStatblock();
    updateAddButtonVisibility();
}

// Tracks whether the current mon was loaded from a .monster file / pasted JSON
var loadedFromFile = false;

function showIdentityNote(text) {
    var el = document.getElementById("identity-expand-note");
    if (!el) return;
    el.textContent = text || "";
    el.hidden = !text;
}

function hideIdentityNote() {
    showIdentityNote("");
}

function openIdentityPicker(members) {
    var list = document.getElementById("identity-picker-list");
    var modal = document.getElementById("identity-picker-modal");
    if (!list || !modal) {
        SavedData.LoadIdentity(CastIdentity.pickDefaultMember(members));
        return;
    }
    list.innerHTML = "";
    var preferred = CastIdentity.pickDefaultMember(members);
    members.forEach(function (member, index) {
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn btn-outline-secondary btn-block text-left mb-2 identity-picker-item";
        if (member === preferred) btn.classList.add("btn-outline-primary");
        var label = (member.name || "Unnamed") + (member.rank ? " · " + member.rank : "");
        if (member.role) label += " — " + member.role;
        if (!CastIdentity.isCombatCapable(member)) label += " (non-combat)";
        btn.textContent = label;
        btn.addEventListener("click", function () {
            if (typeof $ !== "undefined") $("#identity-picker-modal").modal("hide");
            SavedData.LoadIdentity(member);
        });
        list.appendChild(btn);
        if (index === 0 && !preferred) preferred = member;
    });
    if (typeof $ !== "undefined") $("#identity-picker-modal").modal("show");
}

function updateAddButtonVisibility() {
    var el = document.getElementById("monster-add-to-list");
    if (!el) return;
    var name = (mon.name || "").trim();
    var show = name !== "";
    el.style.display = show ? "" : "none";
    if (!show) return;
    var slug = MonsterPresets.slugFromName(name);
    var exists = !!MonsterPresets.getCustomPreset(slug);
    el.textContent = exists ? "Update preset" : "Save preset";
    el.title = exists
        ? "Overwrite custom preset for this name"
        : "Save current statblock as a custom preset";
}

// Functions for saving/loading data
var SavedData = {
    // Saving — when not manually nudged, persist null so the break re-auto-balances on load
    GetSerializableMon: function () {
        let copy = JSON.parse(JSON.stringify(mon));
        if (!separationPointManual)
            copy.separationPoint = null;
        return copy;
    },

    SaveToLocalStorage: () => localStorage.setItem("SavedData", JSON.stringify(SavedData.GetSerializableMon())),

    SaveToFile: () => saveAs(new Blob([JSON.stringify(SavedData.GetSerializableMon())], {
        type: "text/plain;charset=utf-8"
    }), mon.name.toLowerCase() + ".monster"),

    // Retrieving

    RetrieveFromLocalStorage: function () {
        let savedData = localStorage.getItem("SavedData");
        if (savedData != undefined)
            mon = JSON.parse(savedData);
    },

    NormalizeArmor: function () {
        let name = mon.armorName;
        let known = typeof data !== "undefined" && data.armors && Object.prototype.hasOwnProperty.call(data.armors, name);
        if (name === "other")
            return;
        if (!name || !known) {
            let desc = mon.otherArmorDesc != null ? String(mon.otherArmorDesc).trim() : "";
            mon.armorName = (desc && desc !== "10 (armor)") ? "other" : "none";
        }
    },

    ApplyMonster: function (parsed) {
        loadedFromFile = true;
        mon = parsed;
        if (mon.cr != null && mon.cr !== "*" && typeof data !== "undefined" && data.crs && data.crs[mon.cr] == null) {
            mon.cr = CrFunctions.getCrKey();
        }
        SavedData.NormalizeArmor();
        Populate();
        updateAddButtonVisibility();
    },

    presetToMonster: function (preset) {
        var saved = JSON.parse(JSON.stringify(mon));
        try {
            GetVariablesFunctions.SetPreset(preset);
            return JSON.parse(JSON.stringify(mon));
        } catch (e) {
            return null;
        } finally {
            mon = saved;
        }
    },

    resolveClone: function (identity) {
        return new Promise(function (resolve) {
            if (typeof CastIdentity === "undefined") {
                resolve(null);
                return;
            }
            var info = null;
            if (identity.clone && identity.clone.slug) {
                info = { slug: String(identity.clone.slug), source: identity.clone.source || "srd" };
            } else if (!CastIdentity.isNoClone(identity.base) && typeof MonsterPresets !== "undefined") {
                info = MonsterPresets.findPresetByName(identity.base);
            }
            if (!info) {
                resolve(null);
                return;
            }
            var custom = MonsterPresets.getCustomPreset(info.slug);
            if (custom) {
                resolve(JSON.parse(JSON.stringify(custom)));
                return;
            }
            var source = info.source || MonsterPresets.getPresetSource(info.slug) || "srd";
            var cacheKey = monsterPresetCache.cacheId(source, info.slug);
            var cached = monsterPresetCache.get(cacheKey);
            if (cached) {
                resolve(SavedData.presetToMonster(cached));
                return;
            }
            var url = source === "tob"
                ? "https://api.open5e.com/v1/monsters/" + encodeURIComponent(info.slug)
                : "https://api.open5e.com/v2/creatures/" + encodeURIComponent(info.slug) + "/";
            $.getJSON(url, function (jsonArr) {
                var preset = source === "tob" ? jsonArr : normalizeOpen5eV2Creature(jsonArr);
                monsterPresetCache.set(cacheKey, preset);
                resolve(SavedData.presetToMonster(preset));
            }).fail(function () {
                resolve(null);
            });
        });
    },

    LoadIdentity: function (identity) {
        if (identity.edition === "2014" || identity.edition === "2024") {
            if (typeof MonsterPresets !== "undefined" && MonsterPresets.getEdition() !== identity.edition)
                MonsterPresets.setEdition(identity.edition);
        }
        setPresetLoading(true);
        SavedData.resolveClone(identity).then(function (clone) {
            var result = CastIdentity.expand(identity, { clone: clone, data: data });
            setPresetLoading(false);
            SavedData.ApplyMonster(result);
            showIdentityNote(CastIdentity.noteText(identity, !!clone));
        }).catch(function () {
            var result = CastIdentity.expand(identity, { clone: null, data: data });
            setPresetLoading(false);
            SavedData.ApplyMonster(result);
            showIdentityNote(CastIdentity.noteText(identity, false));
        });
    },

    LoadFromText: function (text) {
        let parsed;
        var raw = typeof CastIdentity !== "undefined" ? CastIdentity.unwrapJsonText(text) : String(text || "").trim();
        try {
            parsed = JSON.parse(raw);
        } catch (e) {
            throw new Error("Invalid JSON: " + (e.message || "could not parse"));
        }
        hideIdentityNote();
        if (typeof CastIdentity !== "undefined") {
            var members = CastIdentity.collectMembers(parsed);
            if (members.length > 1) {
                openIdentityPicker(members);
                return;
            }
            if (members.length === 1) {
                SavedData.LoadIdentity(members[0]);
                return;
            }
        }
        SavedData.ApplyMonster(parsed);
    },

    RetrieveFromFile: function () {
        let file = $("#file-upload").prop("files")[0],
            reader = new FileReader();

        reader.onload = function (e) {
            try {
                SavedData.LoadFromText(reader.result);
            } catch (err) {
                window.alert(err.message || "Invalid JSON.");
            }
        };

        reader.readAsText(file);
    },
}

// Update the main stat block
function UpdateStatblock(moveSeparationPoint) {
    // Set Separation Point
    let separationMax = mon.abilities.length + mon.actions.length + mon.bonusActions.length + mon.reactions.length - 1;

    if (mon.isLegendary)
        separationMax += (mon.legendaries.length == 0 ? 1 : mon.legendaries.length);

    if (mon.isMythic)
        separationMax += (mon.mythics.length == 0 ? 1 : mon.mythics.length);

    if (mon.isLair)
        separationMax += (mon.lairs.length == 0 ? 1 : mon.lairs.length);

    if (mon.isRegional)
        separationMax += (mon.regionals.length == 0 ? 1 : mon.regionals.length);

    if (mon.separationPoint == undefined)
        mon.separationPoint = Math.floor(separationMax / 2);

    if (moveSeparationPoint != undefined)
        mon.separationPoint = MathFunctions.Clamp(mon.separationPoint + moveSeparationPoint, 0, separationMax);

    // Save Before Continuing
    SavedData.SaveToLocalStorage();

    // One column or two columns
    let statBlock = $("#stat-block");
    mon.doubleColumns ? statBlock.addClass('wide') : statBlock.removeClass('wide');

    // Name and type
    $("#monster-name").text(mon.name);
    document.title = StringFunctions.RemoveHtmlTags(mon.name) + PAGE_TITLE_SUFFIX;
    $("#monster-type").text(StringFunctions.StringCapitalize(mon.size + " " + mon.type +
        (mon.tag == "" ? ", " : " (" + mon.tag + "), ") + mon.alignment));

    // Armor Class
    $("#armor-class").html(StringFunctions.FormatString(StringFunctions.RemoveHtmlTags(StringFunctions.GetArmorData())));

    // Hit Points
    $("#hit-points").html(StringFunctions.FormatString(StringFunctions.RemoveHtmlTags(StringFunctions.GetHP())));

    // Speed
    $("#speed").html(StringFunctions.FormatString(StringFunctions.RemoveHtmlTags(StringFunctions.GetSpeed())));

    // Initiative
    $("#initiative").html(StringFunctions.RemoveHtmlTags(StringFunctions.GetInitiativeDisplay()));

    // Stats
    let setPts = (id, pts) =>
        $(id).text(pts + " (" + StringFunctions.BonusFormat(MathFunctions.PointsToBonus(pts)) + ")");
    setPts("#strpts", mon.strPoints);
    setPts("#dexpts", mon.dexPoints);
    setPts("#conpts", mon.conPoints);
    setPts("#intpts", mon.intPoints);
    setPts("#wispts", mon.wisPoints);
    setPts("#chapts", mon.chaPoints);

    let propertiesDisplayArr = StringFunctions.GetPropertiesDisplayArr();

    // Display All Properties (except CR)
    let propertiesDisplayList = [];
    propertiesDisplayList.push(StringFunctions.MakePropertyHTML(propertiesDisplayArr[0], true));
    for (let index = 1; index < propertiesDisplayArr.length; index++)
        propertiesDisplayList.push(StringFunctions.MakePropertyHTML(propertiesDisplayArr[index]));
    $("#properties-list").html(propertiesDisplayList.join(""));

    // Challenge Rating
    let crDisplay = CrFunctions.GetString();
    if (crDisplay && crDisplay.length > 0) {
        $("#challenge-rating-line").show();
        $("#challenge-rating").html(StringFunctions.FormatString(StringFunctions.RemoveHtmlTags(crDisplay)));
    }
    else
        $("#challenge-rating-line").hide();

    // Abilities
    let traitsHTML = [];

    if (mon.abilities.length > 0) AddToTraitList(traitsHTML, mon.abilities, "<h3>Traits</h3>");
    if (mon.actions.length > 0) AddToTraitList(traitsHTML, mon.actions, "<h3>Actions</h3>");
    if (mon.bonusActions.length > 0) AddToTraitList(traitsHTML, mon.bonusActions, "<h3>Bonus Actions</h3>");
    if (mon.reactions.length > 0) AddToTraitList(traitsHTML, mon.reactions, "<h3>Reactions</h3>");
    if (mon.isLegendary && (mon.legendaries.length > 0 || mon.legendariesDescription.length > 0))
        AddToTraitList(traitsHTML, mon.legendaries, mon.legendariesDescription == "" ?
            "<h3>Legendary Actions</h3><div class='property-block'></div>" :
            ["<h3>Legendary Actions</h3><div class='property-block'>", StringFunctions.FormatString(ReplaceTags(StringFunctions.RemoveHtmlTags(mon.legendariesDescription))), "</div></br>"], true);
    if (mon.isMythic && mon.isLegendary && (mon.mythics.length > 0 || mon.mythicDescription.length > 0))
        AddToTraitList(traitsHTML, mon.mythics, mon.mythicDescription == "" ?
            "<h3>Mythic Actions</h3><div class='property-block'></div>" :
            ["<h3>Mythic Actions</h3><div class='property-block'>", StringFunctions.FormatString(ReplaceTags(StringFunctions.RemoveHtmlTags(mon.mythicDescription))), "</div></br>"], true);    
    if (mon.isLair && mon.isLegendary && (mon.lairs.length > 0 || mon.lairDescription.length > 0 || mon.lairDescriptionEnd.length > 0)) {
        AddToTraitList(traitsHTML, mon.lairs, mon.lairDescription == "" ?
            "<h3>Lair Actions</h3><div class='property-block'></div>" :
            ["<h3>Lair Actions</h3><div class='property-block'>", StringFunctions.FormatString(ReplaceTags(StringFunctions.RemoveHtmlTags(mon.lairDescription))), "</div></br><ul>"], false, true);
        traitsHTML.push("</ul>" + StringFunctions.FormatString(ReplaceTags(StringFunctions.RemoveHtmlTags(mon.lairDescriptionEnd))));
    }
    if (mon.isRegional && mon.isLegendary && (mon.regionals.length > 0 || mon.regionalDescription.length > 0 || mon.regionalDescriptionEnd.length > 0)) {
        AddToTraitList(traitsHTML, mon.regionals, mon.regionalDescription == "" ?
            "<h3>Regional Effects</h3><div class='property-block'></div>" :
            ["<h3>Regional Effects</h3><div class='property-block'>", StringFunctions.FormatString(ReplaceTags(StringFunctions.RemoveHtmlTags(mon.regionalDescription))), "</div></br><ul>"], false, true);
        traitsHTML.push("</ul>" + StringFunctions.FormatString(ReplaceTags(StringFunctions.RemoveHtmlTags(mon.regionalDescriptionEnd))));
    }

    // Add traits, taking into account the width of the block (one column or two columns)
    let leftTraitsArr = [],
        rightTraitsArr = [],
        separationCounter = 0;
    for (let index = 0; index < traitsHTML.length; index++) {
        let trait = traitsHTML[index],
            raiseCounter = true;
        if (trait[0] == "*") {
            raiseCounter = false;
            trait = trait.substr(1);
        }
        (separationCounter < mon.separationPoint ? leftTraitsArr : rightTraitsArr).push(trait);
        if (raiseCounter)
            separationCounter++;
    }
    $("#traits-list-left").html(leftTraitsArr.join(""));
    $("#traits-list-right").html(rightTraitsArr.join(""));

    // Show or hide the separator input depending on how many columns there are
    FormFunctions.ShowHideSeparatorInput();

    if (typeof DiceRoller !== "undefined") {
        DiceRoller.decorate(document.getElementById("stat-block"));
    }
    if (typeof SpellLinker !== "undefined") {
        SpellLinker.decorate(document.getElementById("stat-block"));
    }
}

// Function used by UpdateStatblock for abilities
function AddToTraitList(traitsHTML, traitsArr, addElements, isLegendary = false, isLairRegional = false) {

    // Add specific elements to the beginning of the array, usually a header
    if (addElements != undefined) {
        if (Array.isArray(addElements)) {
            for (let index = 0; index < addElements.length; index++)
                traitsHTML.push("*" + addElements[index]);
        } else
            traitsHTML.push("*" + addElements);
    }

    // There's a small difference in formatting for legendary actions and lair/regional actions
    for (let index = 0; index < traitsArr.length; index++) {
        if (isLegendary) {
            traitsHTML.push(StringFunctions.MakeTraitHTMLLegendary(traitsArr[index].name, ReplaceTags(traitsArr[index].desc)));
        } else if (isLairRegional) {
            traitsHTML.push(StringFunctions.MakeTraitHTMLLairRegional(traitsArr[index].name, ReplaceTags(traitsArr[index].desc)));
        } else {
            traitsHTML.push(StringFunctions.MakeTraitHTML(traitsArr[index].name, ReplaceTags(traitsArr[index].desc)));
        }
    }
}

function ReplaceTags(desc) {
    const bracketExp = /\[(.*?)\]/g,
        damageExp = /\d*d\d+/,
        bonusExp = /^[+-] ?(\d+)$/;
    let matches = [],
        match = null;
    while ((match = bracketExp.exec(desc)) != null)
        matches.push(match);

    matches.forEach(function (match) {
        const GetPoints = (pts) => data.statNames.includes(pts) ? MathFunctions.PointsToBonus(mon[pts + "Points"]) : null;
        let readString = match[1].toLowerCase().replace(/ +/g, ' ').trim();

        if (readString.length > 0) {
            if (readString == "mon") {
                if (mon.shortName && mon.shortName.length > 0)
                    desc = desc.replace(match[0], mon.shortName);
                else
                    desc = desc.replace(match[0], mon.name);
            }
            else if (readString == "mons") {
                if (mon.pluralName && mon.pluralName.length > 0)
                    desc = desc.replace(match[0], mon.pluralName);
                else
                    desc = desc.replace(match[0], mon.name);
            }
            else {
                let readPosition = 0,
                    type = null,
                    statPoints = GetPoints(readString.substring(0, 3)),
                    bonus = 0,
                    roll = null;

                // Get stat mods
                if (statPoints != null) {
                    bonus = statPoints;
                    readPosition = 3;
                    type = "stat";
                    if (readString.length > 3) {
                        if (readString.substring(3, 7) == " atk") {
                            bonus += CrFunctions.GetProf();
                            readPosition = 7;
                            type = "atk";
                        } else if (readString.substring(3, 8) == " save") {
                            bonus += CrFunctions.GetProf() + 8;
                            readPosition = 8;
                            type = "save";
                        }
                    }

                    if (readPosition < readString.length) {
                        if (readString[readPosition] == " ")
                            readPosition++;
                        else
                            type = "error";
                    }
                }

                // Get roll
                if ((type == null || type == "stat") && readPosition < readString.length) {
                    let nextSpace = readString.indexOf(" ", readPosition),
                        nextToken = nextSpace >= 0 ? readString.substring(readPosition, nextSpace) : readString.substring(readPosition);

                    if (damageExp.test(nextToken)) {
                        roll = nextToken;
                        readPosition += nextToken.length;
                        type = "dmg";

                        if (readPosition < readString.length) {
                            if (readString[readPosition] == " ")
                                readPosition++;
                            else
                                type = "error";
                        }
                    }
                }

                // Get bonus
                if (type != "error" && readPosition < readString.length) {
                    let nextToken = readString.substring(readPosition),
                        bonusMatch = nextToken.match(bonusExp);
                    if (bonusMatch)
                        bonus += nextToken[0] == "-" ? -parseInt(bonusMatch[1]) : parseInt(bonusMatch[1]);
                    else
                        type = "error";
                }

                // Make the string
                if (type != null && type != "error") {
                    let replaceString = null;
                    switch (type) {
                        case "stat":
                        case "atk":
                            replaceString = StringFunctions.BonusFormat(bonus);
                            break;
                        case "save":
                            replaceString = bonus;
                            break;
                        case "dmg":
                            let splitRoll = roll.split("d"),
                                multiplier = splitRoll[0].length > 0 ? parseInt(splitRoll[0]) : 1,
                                dieSize = parseInt(splitRoll[1]);
                            replaceString = Math.max(Math.floor(multiplier * ((dieSize + 1) / 2) + bonus), 1) + " (" + multiplier + "d" + dieSize;
                            replaceString += bonus > 0 ?
                                " + " + bonus : bonus < 0 ?
                                    " - " + -bonus : "";
                            replaceString += ")";
                            break;
                    }
                    desc = desc.replace(match[0], replaceString);
                }
            }
        }
    });

    return desc;
}

// Homebrewery/GM Binder markdown
function TryMarkdown() {
    let markdownWindow = window.open();
    let markdown = ['<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/><title>', StringFunctions.RemoveHtmlTags(String(mon.name)), '</title><link rel="shortcut icon" type="image/x-icon" href="./dndimages/favicon.ico" /></head><body>'];
    
    markdown.push(
        "<h2>Homebrewery V3</h2>",
        BuildMarkdown(V3_MARKDOWN),
        "<h2>Homebrewery (Legacy)/GM Binder Markdown</h2>",
        BuildMarkdown(LEGACY_MARKDOWN));


    markdown.push("</body></html>");

    markdownWindow.document.write(markdown.join(""));
}

function BuildMarkdown(isV3Markdown) {
    let markdownLines = [];

    if (isV3Markdown) {
        markdownLines.push(`{{monster,frame${mon.doubleColumns ? ",wide" : ""}`);
    }
    else {
        if (mon.doubleColumns) {
            markdownLines.push("___");  
        }
        markdownLines.push("___");
    }

    markdownLines.push(
        `## ${mon.name}`,
        `*${StringFunctions.StringCapitalize(mon.size)} ${mon.type}${mon.tag != "" ? ` (${mon.tag})`  : ""}, ${mon.alignment}*`,
        `___`,
        PrintMarkdownProperty(isV3Markdown, "Armor Class", StringFunctions.FormatString(StringFunctions.GetArmorData())),
        PrintMarkdownProperty(isV3Markdown, "Initiative", StringFunctions.GetInitiativeDisplay()),
        PrintMarkdownProperty(isV3Markdown, "Hit Points", StringFunctions.GetHP()), 
        PrintMarkdownProperty(isV3Markdown, "Speed", StringFunctions.GetSpeed()),
        `___`);
    AddMarkdownAttributesTable(markdownLines);
    markdownLines.push("___");

    let propertiesDisplayArr = StringFunctions.GetPropertiesDisplayArr();

    for (let index = 0; index < propertiesDisplayArr.length; index++) {
        markdownLines.push(
            PrintMarkdownProperty(isV3Markdown, 
            propertiesDisplayArr[index].name, 
            Array.isArray(propertiesDisplayArr[index].arr) ? propertiesDisplayArr[index].arr.join(", ") : propertiesDisplayArr[index].arr));
    }

    markdownLines.push(
        PrintMarkdownProperty(isV3Markdown, "Challenge", mon.cr == "*" ? mon.customCr : CrFunctions.GetString()),
        "___");

    AddMarkdownTraitSection(markdownLines, isV3Markdown, "Traits", mon.abilities);
    AddMarkdownTraitSection(markdownLines, isV3Markdown, "Actions", mon.actions);
    AddMarkdownTraitSection(markdownLines, isV3Markdown, "Bonus Actions", mon.bonusActions);
    AddMarkdownTraitSection(markdownLines, isV3Markdown, "Reactions", mon.reactions);

    if (mon.isLegendary) {
        AddMarkdownTraitSection(markdownLines, isV3Markdown, "Legendary Actions", mon.legendaries, mon.legendariesDescription, null, LEGENDARY);
        if (mon.isMythic) AddMarkdownTraitSection(markdownLines, isV3Markdown, "Mythic Actions", mon.mythics, mon.mythicDescription, null, MYTHIC);
        if (mon.isLair) AddMarkdownTraitSection(markdownLines, isV3Markdown, "Lair Actions", mon.lairs, mon.lairDescription, mon.lairDescriptionEnd, LAIR);
        if (mon.isRegional) AddMarkdownTraitSection(markdownLines, isV3Markdown, "Regional Effects", mon.regionals, mon.regionalDescription, mon.regionalDescriptionEnd, REGIONAL);
    }

    if (isV3Markdown) {
        markdownLines.push("}}");
    }
    else 
    {
        LegacyMarkdownFormating(markdownLines);
    }

    return ConvertMarkdownToHtmlString(markdownLines);
}

function PrintMarkdownProperty(isV3Markdown, name, value) {
    if (isV3Markdown) {
        return `**${name}** :: ${value}`;
    }
    else {
        return `- **${name}** ${value}`;
    }
}

function AddMarkdownAttributesTable(markdown) {
    markdown.push(
        `|STR|DEX|CON|INT|WIS|CHA|`,
        `|:---:|:---:|:---:|:---:|:---:|:---:|`,
        `|${mon.strPoints} (${StringFunctions.BonusFormat(MathFunctions.PointsToBonus(mon.strPoints))})|` +
        `${mon.dexPoints} (${StringFunctions.BonusFormat(MathFunctions.PointsToBonus(mon.dexPoints))})|` +
        `${mon.conPoints} (${StringFunctions.BonusFormat(MathFunctions.PointsToBonus(mon.conPoints))})|` +
        `${mon.intPoints} (${StringFunctions.BonusFormat(MathFunctions.PointsToBonus(mon.intPoints))})|` +
        `${mon.wisPoints} (${StringFunctions.BonusFormat(MathFunctions.PointsToBonus(mon.wisPoints))})|` +
        `${mon.chaPoints} (${StringFunctions.BonusFormat(MathFunctions.PointsToBonus(mon.chaPoints))})|`);
}

function AddMarkdownTraitSection(markdownLines, isV3Markdown, sectionTitle, traitArr, sectionHeader = null, sectionEnd = null, formatOptions = "") {
    if (traitArr.length == 0 && !sectionHeader && !sectionEnd)
    {
        return;
    }
    
    let traitDiv = isV3Markdown ? ":" : "";
    let legendary = formatOptions === LEGENDARY;
    let lairOrRegional = formatOptions === LAIR || formatOptions === REGIONAL;

    if (sectionTitle) markdownLines.push(`### ${sectionTitle}`);
    if (sectionHeader) markdownLines.push(ReplaceTags(sectionHeader), traitDiv);

    if (traitArr.length != 0) {
        for (let index = 0; index < traitArr.length; index++) {
            let desc = ReplaceTags(traitArr[index].desc)
                .replace(/(\r\n|\r|\n)\s*(\r\n|\r|\n)/g, '\n>\n')
                .replace(/(\r\n|\r|\n)>/g, `\&lt;br&gt;<br>`)
                .replace(/(\r\n|\r|\n)/g, `\&lt;br&gt;<br> &amp;nbsp;&amp;nbsp;&amp;nbsp;&amp;nbsp;`);
            
            let traitString = (legendary ? "**" : (lairOrRegional ? "* " : "***")) +
            (lairOrRegional ? "" : traitArr[index].name) +
            (legendary ? ".** " : lairOrRegional ? "" : (".*** ")) +
            desc;

            traitString.split("<br>").forEach(line => markdownLines.push(line))
            if (index + 1 < traitArr.length)
            {
                markdownLines.push(traitDiv);
            }
        }
    }

    if (sectionEnd && traitArr.length != 0) markdownLines.push(traitDiv);
    if (sectionEnd) markdownLines.push(ReplaceTags(sectionEnd));
}

function LegacyMarkdownFormating(markdownLines) {
    // Append each line with a >
    // Skip first 1 or 2 lines depending if its wide frame or not
    let startingIndex = mon.doubleColumns ? 2 : 1; 

    for (let index = startingIndex; index < markdownLines.length; index++)
    {
        markdownLines[index] = `> ${markdownLines[index]}`;
    }
}

function ConvertMarkdownToHtmlString(markdownLines) {
    // Add line breaks and code tags
    let builtLines = [];
    
    markdownLines.forEach(line => {
        line.split("<br>").forEach(subLine => {
            builtLines.push(`${StringFunctions.RemoveHtmlTags(subLine)}<br>`);
        });
    });

    return `<code>${builtLines.join("")}</code>`
}

// Functions for form-setting
var FormFunctions = {
    // Set the forms
    SetForms: function () {
        // Name and type
        $("#name-input").val(mon.name);
        $("#size-input").val(mon.size);

        if (data.types.includes(mon.type))
            $("#type-input").val(mon.type);
        else {
            $("#type-input").val("*");
            $("#other-type-input").val(mon.type);
        }
        this.ShowHideTypeOther();

        // Tag and Alignment
        $("#tag-input").val(mon.tag);
        $("#alignment-input").val(mon.alignment);

        // Armor Class
        $("#armor-input").val(mon.armorName);
        $("#shield-input").prop("checked", (mon.shieldBonus > 0 ? true : false));
        $("#natarmor-input").val(mon.natArmorBonus);
        $("#otherarmor-input").val(mon.otherArmorDesc);
        this.ShowHideOtherArmor();

        // Hit Dice
        $("#hitdice-input").val(mon.hitDice);
        $("#hp-text-input").val(StringFunctions.GetHP());
        $("#custom-hp-input").prop("checked", mon.customHP);
        this.ShowHideCustomHP();

        // Speeds
        $("#speed-input").val(mon.speed);
        $("#burrow-speed-input").val(mon.burrowSpeed);
        $("#climb-speed-input").val(mon.climbSpeed);
        $("#fly-speed-input").val(mon.flySpeed);
        $("#hover-input").prop("checked", mon.hover);
        this.ShowHideHoverBox();
        $("#swim-speed-input").val(mon.swimSpeed);
        $("#custom-speed-prompt").val(mon.speedDesc);
        $("#custom-speed-input").prop("checked", mon.customSpeed);
        this.ShowHideCustomSpeed();

        // Stats
        this.SetStatForm("str", mon.strPoints);
        this.SetStatForm("dex", mon.dexPoints);
        this.SetStatForm("con", mon.conPoints);
        this.SetStatForm("int", mon.intPoints);
        this.SetStatForm("wis", mon.wisPoints);
        this.SetStatForm("cha", mon.chaPoints);
        if (typeof mon.initiativeBonus === "number" && !isNaN(mon.initiativeBonus))
            $("#initiative-bonus-input").val(mon.initiativeBonus);
        else
            $("#initiative-bonus-input").val("");
        this.UpdateInitiativeHint();

        // Senses
        $("#blindsight-input").val(mon.blindsight);
        $("#blindness-input").prop("checked", mon.blind);
        this.ShowHideBlindBox();
        $("#darkvision-input").val(mon.darkvision);
        $("#tremorsense-input").val(mon.tremorsense);
        $("#truesight-input").val(mon.truesight);

        // Properties
        this.MakeDisplayList("sthrows", true);
        this.MakeDisplayList("skills", true);
        this.MakeDisplayList("conditions", true);
        this.MakeDisplayList("damage", true);
        this.ShowHideDamageOther();
        this.MakeDisplayList("languages", false);
        $("#understands-but-input").val(mon.understandsBut);
        this.ShowHideLanguageOther();
        $("#telepathy-input").val(mon.telepathy);

        // Abilities
        $("#short-name-input").val(mon.shortName);
        $("#plural-name-input").val(mon.pluralName);
        this.MakeDisplayList("abilities", false, true);
        this.MakeDisplayList("actions", false, true);
        this.MakeDisplayList("bonusActions", false, true);
        this.MakeDisplayList("reactions", false, true);
        this.MakeDisplayList("legendaries", false, true);
        this.MakeDisplayList("mythics", false, true);
        this.MakeDisplayList("lairs", false, true);
        this.MakeDisplayList("regionals", false, true);

        // Is Legendary?	
        $("#is-legendary-input").prop("checked", mon.isLegendary);
        this.ShowHideLegendaryCreature();

        // Is Mythic?	
        $("#is-mythic-input").prop("checked", mon.isMythic);
        this.ShowHideMythicCreature();

        // Is Lair?	
        $("#has-lair-input").prop("checked", mon.isLair);
        this.ShowHideLair();

        // Is Regional?	
        $("#has-regional-input").prop("checked", mon.isRegional);
        this.ShowHideRegional();

        // Challenge Rating
        $("#cr-input").val(mon.cr);
        $("#custom-cr-input").val(mon.customCr);
        // custom-prof-input is type="number"; avoid setting boolean false or non-numeric values
        $("#custom-prof-input").val(typeof mon.customProf === "number" ? mon.customProf : "");
        this.ChangeCRForm();

        // Column Radio Buttons
        this.ChangeColumnRadioButtons();
    },

    // Show/Hide form options to make it less overwhelming - only call these from SetForms or HTML elements
    ShowHideHtmlElement: function (element, show) {
        show ? $(element).show() : $(element).hide();
    },

    ShowHideTypeOther: function () {
        this.ShowHideHtmlElement("#other-type-input", $("#type-input").val() == "*");
    },

    ShowHideCustomHP: function () {
        $("#hitdice-input-prompt, #hp-text-input-prompt").hide();
        if ($("#custom-hp-input").prop('checked'))
            $("#hp-text-input-prompt").show();
        else
            $("#hitdice-input-prompt").show();
    },
    ShowHideOtherArmor: function () {
        $("#natarmor-prompt, #otherarmor-prompt").hide();
        if ($("#armor-input").val() == "natural armor")
            $("#natarmor-prompt").show();
        else if ($("#armor-input").val() == "other")
            $("#otherarmor-prompt").show();
    },
    ShowHideCustomSpeed: function () {
        $(".normal-speed-col, .custom-speed-col").hide();
        if ($("#custom-speed-input").prop('checked'))
            $(".custom-speed-col").show();
        else
            $(".normal-speed-col").show();
    },

    ShowHideDamageOther: function () {
        this.ShowHideHtmlElement("#other-damage-input", $("#damagetypes-input").val() == "*");
    },

    ShowHideLanguageOther: function () {
        this.ShowHideHtmlElement("#other-language-input", $("#languages-input").val() == "*");
    },

    ShowHideHoverBox: function () {
        this.ShowHideHtmlElement("#hover-box-note", $("#fly-speed-input").val() > 0);
    },

    ShowHideBlindBox: function () {
        this.ShowHideHtmlElement("#blind-box-note", $("#blindsight-input").val() > 0);
    },

    ShowHideSeparatorInput: function () {
        this.ShowHideHtmlElement("#left-separator-button", mon.doubleColumns);
        this.ShowHideHtmlElement("#right-separator-button", mon.doubleColumns);
        this.ShowHideHtmlElement("#reset-separator-button", mon.doubleColumns);
    },

    ShowHideLegendaryCreature: function () {
        if ($("#is-legendary-input:checked").val()) {
            $("#add-legendary-button, #legendary-actions-form").show();
            if ($("#is-mythic-input:checked").val())
                $("#add-mythic-button, #mythic-actions-form").show();
            if ($("#has-lair-input:checked").val())
                $("#add-lair-button, #lair-actions-form").show();
            if ($("#has-regional-input:checked").val())
                $("#add-regional-button, #regional-actions-form").show();
        } else {
            $("#add-legendary-button, #legendary-actions-form").hide();
            $("#add-mythic-button, #mythic-actions-form").hide();
            $("#add-lair-button, #add-regional-button, #lair-actions-form, #regional-actions-form").hide();
        }
    },

    ShowHideMythicCreature: function () {
        $("#is-mythic-input:checked").val() ?
            $("#add-mythic-button, #mythic-actions-form").show() :
            $("#add-mythic-button, #mythic-actions-form").hide();
    },

    ShowHideLair: function () {
        $("#has-lair-input:checked").val() ?
            $("#add-lair-button, #lair-actions-form").show() :
            $("#add-lair-button, #lair-actions-form").hide();
    },

    ShowHideRegional: function () {
        $("#has-regional-input:checked").val() ?
            $("#add-regional-button, #regional-actions-form").show() :
            $("#add-regional-button, #regional-actions-form").hide();
    },

    ShowHideFormatHelper: function () {
        this.ShowHideHtmlElement("#format-helper", $("#format-helper-checkbox:checked").val())
    },

    // Set the ability bonus given ability scores
    ChangeBonus: function (stat) {
        $("#" + stat + "bonus").html(StringFunctions.RemoveHtmlTags(StringFunctions.BonusFormat(MathFunctions.PointsToBonus($("#" + stat + "-input").val()))));
        if (stat === "dex") {
            mon.dexPoints = $("#dex-input").val();
            this.UpdateInitiativeHint();
        }
    },

    UpdateInitiativeHint: function () {
        var hint = document.getElementById("initiative-bonus-auto");
        if (!hint) return;
        var bonus = MathFunctions.GetInitiativeBonusAuto();
        hint.textContent = "Auto " + StringFunctions.BonusFormat(bonus) + " (" + (10 + bonus) + ")";
    },

    // Set the proficiency bonus based on the monster's CR
    ChangeCRForm: function () {
        if (mon.cr == "*") {
            $("#prof-bonus").hide();
            $("#custom-cr").show();
            $("#custom-cr-input").val(mon.customCr);
            $("#custom-prof-input").val(typeof mon.customProf === "number" ? mon.customProf : "");
        }
        else {
            $("#prof-bonus").show();
            $("#prof-bonus").html("(Proficiency Bonus: +" + StringFunctions.RemoveHtmlTags(CrFunctions.GetProf()) + ")");
            $("#custom-cr").hide();
        }
        this.UpdateInitiativeHint();
    },

    // For setting the column radio buttons based on saved data
    ChangeColumnRadioButtons: function () {
        $("#1col-input").prop("checked", !mon.doubleColumns);
        $("#2col-input").prop("checked", mon.doubleColumns);
    },

    // For setting the legendary action description
    SetLegendaryDescriptionForm: function () {
        $("#legendaries-descsection-input").val(mon.legendariesDescription);
    },

    // For setting the mythic action description
    SetMythicDescriptionForm: function () {
        $("#mythic-descsection-input").val(mon.mythicDescription);
    },

    // For setting the lair action description
    SetLairDescriptionForm: function () {
        $("#lair-descsection-input").val(mon.lairDescription);
    },

    // For setting the regional effect end description
    SetLairDescriptionEndForm: function () {
        $("#lair-end-descsection-input").val(mon.lairDescriptionEnd);
    },

    // For setting the regional effect description
    SetRegionalDescriptionForm: function () {
        $("#regional-descsection-input").val(mon.regionalDescription);
    },

    // For setting the regional effect end description
    SetRegionalDescriptionEndForm: function () {
        $("#regional-end-descsection-input").val(mon.regionalDescriptionEnd);
    },

    SetCommonAbilitiesDropdown: function () {
        $("#common-ability-input").html("");
        for (let index = 0; index < data.commonAbilities.length; index++)
            $("#common-ability-input").append("<option value='" + index + "'>" + data.commonAbilities[index].name + "</option>");
    },

    // Set ability scores and bonuses
    SetStatForm: function (statName, statPoints) {
        $("#" + statName + "-input").val(statPoints);
        $("#" + statName + "bonus").html(StringFunctions.RemoveHtmlTags(StringFunctions.BonusFormat(MathFunctions.PointsToBonus(statPoints))));
    },

    // Make a list of removable items and add it to the editor
    MakeDisplayList: function (arrName, capitalize, isBlock = false) {
        if (typeof mon[arrName] == 'undefined')
            mon[arrName] = [];
        let arr = (arrName == "damage" ? mon.damagetypes.concat(mon.specialdamage) : mon[arrName]),
            displayArr = [],
            content = "",
            arrElement = "#" + arrName + "-input-list";
        for (let index = 0; index < arr.length; index++) {
            let element = arr[index],
                elementName = capitalize ? StringFunctions.StringCapitalize(element.name) : element.name,
                note = element.hasOwnProperty("note") ? element.note : "";

            const label = StringFunctions.FormatString(StringFunctions.RemoveHtmlTags(elementName + note), false);
            if (arrName == "languages") {
                content = "<b>" + label + (element.speaks || element.speaks == undefined ? "" : " (understands)") + "</b>";
            }
            else
                content = "<b>" + label + (element.hasOwnProperty("desc") ?
                    ":</b> " + StringFunctions.FormatString(StringFunctions.RemoveHtmlTags(String(element.desc)), isBlock) : "</b>");

            let functionArgs = arrName + "\", " + index + ", " + capitalize + ", " + isBlock,
                imageHTML = "<img class='statblock-image' src='dndimages/x-icon.png' alt='Remove' title='Remove' onclick='FormFunctions.RemoveDisplayListItem(\"" + functionArgs + ")'>";
            if (isBlock)
                imageHTML += " <img class='statblock-image' src='dndimages/edit-icon.png' alt='Edit' title='Edit' onclick='FormFunctions.EditDisplayListItem(\"" + functionArgs + ")'>" +
                    " <img class='statblock-image' src='dndimages/up-icon.png' alt='Up' title='Up' onclick='FormFunctions.SwapDisplayListItem(\"" + arrName + "\", " + index + ", -1)'>" +
                    " <img class='statblock-image' src='dndimages/down-icon.png' alt='Down' title='Down' onclick='FormFunctions.SwapDisplayListItem(\"" + arrName + "\", " + index + ", 1)'>";
            displayArr.push("<li> " + imageHTML + " " + content + "</li>");
        }
        $(arrElement).html(displayArr.join(""));

        $(arrElement).parent()[arr.length == 0 ? "hide" : "show"]();
    },

    // Remove an item from a display list and update it
    RemoveDisplayListItem: function (arrName, index, capitalize, isBlock) {
        let arr;
        if (arrName == "damage") {
            if (mon.damagetypes.length - index > 0)
                arr = mon.damagetypes;
            else {
                index -= mon.damagetypes.length;
                arr = mon.specialdamage;
            }
        } else
            arr = mon[arrName];
        arr.splice(index, 1);
        this.MakeDisplayList(arrName, capitalize, isBlock);
    },

    // Bring an item into the abilities textbox for editing
    EditDisplayListItem: function (arrName, index, capitalize) {
        let item = mon[arrName][index];
        $("#abilities-name-input").val(item.name);
        $("#abilities-desc-input").val(item.desc);
    },

    // Change position
    SwapDisplayListItem: function (arrName, index, swap) {
        arr = mon[arrName];
        if (index + swap < 0 || index + swap >= arr.length) return;
        let temp = arr[index + swap];
        arr[index + swap] = arr[index];
        arr[index] = temp;
        this.MakeDisplayList(arrName, false, true);
    },

    // Initialize Forms
    InitForms: function () {
        let dropdownBuffer = [
            "<option value=*>Custom CR</option>",
            "<option value=0>0 (", data.crs["0"].xp, " XP)</option>",
            "<option value=1/8>1/8 (", data.crs["1/8"].xp, " XP)</option>",
            "<option value=1/4>1/4 (", data.crs["1/4"].xp, " XP)</option>",
            "<option value=1/2>1/2 (", data.crs["1/2"].xp, " XP)</option>"
        ];
        for (let cr = 1; cr <= 30; cr++)
            dropdownBuffer.push("<option value=", cr, ">", cr, " (", data.crs[cr].xp, " XP)</option>");
        $("#cr-input").html(dropdownBuffer.join(""));
    }
}

// Per-monster API response cache (in-memory + localStorage, 7-day TTL, max 100 entries).
// Keys are source-qualified: "srd:srd-2024_wererat", "srd:srd_wererat", "tob:wererat".
var monsterPresetCache = (function () {
    var MEMORY = {};
    var CACHE_KEY = "open5e-monster-cache-v2";
    var TTL_MS = 7 * 24 * 60 * 60 * 1000;
    var MAX_ENTRIES = 100;

    function cacheId(source, slug) {
        return (source || "srd") + ":" + slug;
    }

    function get(id) {
        if (MEMORY[id]) return MEMORY[id];
        try {
            var raw = localStorage.getItem(CACHE_KEY);
            if (!raw) return null;
            var parsed = JSON.parse(raw);
            if (!parsed || !parsed.entries) return null;
            var ent = parsed.entries[id];
            if (!ent || !ent.data) return null;
            if (Date.now() - (ent.fetchedAt || 0) > TTL_MS) return null;
            MEMORY[id] = ent.data;
            return ent.data;
        } catch (e) {
            return null;
        }
    }

    function set(id, data) {
        MEMORY[id] = data;
        try {
            var raw = localStorage.getItem(CACHE_KEY);
            var parsed = raw ? JSON.parse(raw) : { entries: {}, order: [] };
            if (!parsed.entries) parsed.entries = {};
            if (!parsed.order) parsed.order = [];
            parsed.entries[id] = { data: data, fetchedAt: Date.now() };
            var idx = parsed.order.indexOf(id);
            if (idx !== -1) parsed.order.splice(idx, 1);
            parsed.order.push(id);
            while (parsed.order.length > MAX_ENTRIES) {
                var old = parsed.order.shift();
                delete parsed.entries[old];
            }
            localStorage.setItem(CACHE_KEY, JSON.stringify(parsed));
        } catch (e) { /* ignore */ }
    }

    return { get: get, set: set, cacheId: cacheId };
})();

// Map Open5e v2 creature JSON into the flat v1-like shape SetPreset expects.
function normalizeOpen5eV2Creature(raw) {
    if (!raw || typeof raw !== "object") return raw;

    function nestName(val, fallback) {
        if (val == null) return fallback || "";
        if (typeof val === "string") return val;
        if (typeof val === "object" && val.name) return String(val.name);
        return fallback || "";
    }

    function deriveSave(ability) {
        var saves = raw.saving_throws || {};
        var mods = raw.modifiers || {};
        if (!Object.prototype.hasOwnProperty.call(saves, ability)) return null;
        if (saves[ability] !== mods[ability]) return saves[ability];
        return null;
    }

    function formatActionName(action) {
        var name = (action.name || "").trim();
        if (action.limited_to_form)
            name += " (" + action.limited_to_form + ")";
        var limits = action.usage_limits;
        if (limits && limits.type === "PER_DAY" && limits.param != null)
            name += " (" + limits.param + "/Day)";
        return name;
    }

    function mapActions(actionType) {
        var list = Array.isArray(raw.actions) ? raw.actions.slice() : [];
        list.sort(function (a, b) {
            var ao = a.order_in_statblock != null ? a.order_in_statblock : 0;
            var bo = b.order_in_statblock != null ? b.order_in_statblock : 0;
            return ao - bo;
        });
        return list.filter(function (a) {
            return a && a.action_type === actionType;
        }).map(function (a) {
            return { name: formatActionName(a), desc: a.desc || "" };
        });
    }

    function buildSenses() {
        var parts = [];
        if (raw.blindsight_range)
            parts.push("blindsight " + raw.blindsight_range + " ft.");
        if (raw.darkvision_range)
            parts.push("darkvision " + raw.darkvision_range + " ft.");
        if (raw.tremorsense_range)
            parts.push("tremorsense " + raw.tremorsense_range + " ft.");
        if (raw.truesight_range)
            parts.push("truesight " + raw.truesight_range + " ft.");
        if (raw.passive_perception != null && raw.passive_perception !== "")
            parts.push("passive Perception " + raw.passive_perception);
        return parts.join(", ");
    }

    var scores = raw.ability_scores || {};
    var ri = raw.resistances_and_immunities || {};
    var speedSrc = raw.speed || {};
    var speedAll = raw.speed_all || {};
    var speed = {
        walk: speedSrc.walk != null ? speedSrc.walk : 0
    };
    if (speedSrc.burrow) speed.burrow = speedSrc.burrow;
    if (speedSrc.climb) speed.climb = speedSrc.climb;
    if (speedSrc.fly) speed.fly = speedSrc.fly;
    if (speedSrc.swim) speed.swim = speedSrc.swim;
    if (speedAll.hover || speedSrc.hover) speed.hover = true;

    var langs = "";
    if (raw.languages) {
        if (typeof raw.languages === "string") langs = raw.languages;
        else if (raw.languages.as_string) langs = raw.languages.as_string;
    }
    langs = String(langs).replace(/;/g, ",");

    var subtype = "";
    if (raw.subtype) subtype = nestName(raw.subtype);
    else if (raw.subcategory) subtype = nestName(raw.subcategory);

    var traits = Array.isArray(raw.traits) ? raw.traits.map(function (t) {
        return { name: (t.name || "").trim(), desc: t.desc || "" };
    }) : [];

    var actions = mapActions("ACTION");
    var bonusActions = mapActions("BONUS_ACTION");
    var reactions = mapActions("REACTION");
    var legendaryActions = mapActions("LEGENDARY_ACTION");

    return {
        name: raw.name || "",
        size: nestName(raw.size, "Medium"),
        type: nestName(raw.type, "humanoid"),
        subtype: subtype,
        alignment: raw.alignment || "",
        armor_class: raw.armor_class,
        armor_desc: null,
        hit_points: raw.hit_points,
        hit_dice: raw.hit_dice || "1d8",
        speed: speed,
        strength: scores.strength,
        dexterity: scores.dexterity,
        constitution: scores.constitution,
        intelligence: scores.intelligence,
        wisdom: scores.wisdom,
        charisma: scores.charisma,
        strength_save: deriveSave("strength"),
        dexterity_save: deriveSave("dexterity"),
        constitution_save: deriveSave("constitution"),
        intelligence_save: deriveSave("intelligence"),
        wisdom_save: deriveSave("wisdom"),
        charisma_save: deriveSave("charisma"),
        skills: raw.skill_bonuses || {},
        damage_vulnerabilities: ri.damage_vulnerabilities_display || "",
        damage_resistances: ri.damage_resistances_display || "",
        damage_immunities: ri.damage_immunities_display || "",
        condition_immunities: ri.condition_immunities_display || "",
        senses: buildSenses(),
        languages: langs,
        challenge_rating: raw.challenge_rating,
        special_abilities: traits,
        actions: actions,
        bonusActions: bonusActions.length ? bonusActions : null,
        reactions: reactions.length ? reactions : null,
        legendary_actions: legendaryActions.length ? legendaryActions : null,
        legendary_desc: raw.legendary_desc || null,
        mythic_actions: null,
        mythic_desc: null,
        lair_actions: null,
        lair_desc: null,
        regional_actions: null,
        regional_desc: null,
        initiative_bonus: (function () {
            if (raw.initiative_bonus != null && isFinite(Number(raw.initiative_bonus)))
                return Number(raw.initiative_bonus);
            if (typeof raw.initiative === "number" && isFinite(raw.initiative))
                return Number(raw.initiative);
            if (raw.initiative && typeof raw.initiative === "object") {
                if (raw.initiative.modifier != null && isFinite(Number(raw.initiative.modifier)))
                    return Number(raw.initiative.modifier);
                if (raw.initiative.bonus != null && isFinite(Number(raw.initiative.bonus)))
                    return Number(raw.initiative.bonus);
            }
            return null;
        })()
    };
}

function setPresetLoading(loading) {
    var btn = document.getElementById("monster-select-button");
    var el = document.getElementById("monster-preset-loading");
    if (btn) btn.disabled = loading;
    if (el) el.style.display = loading ? "inline" : "none";
}

// Input functions to be called only through HTML
var InputFunctions = {
    // Get all variables from a preset (reads slug from searchable monster input)
    GetPreset: function () {
        var slug = document.getElementById("monster-select-slug") ? document.getElementById("monster-select-slug").value : "";
        if (slug === "") return;
        loadedFromFile = false;
        hideIdentityNote();
        if (slug === "default") {
            GetVariablesFunctions.SetPreset(data.defaultPreset);
            FormFunctions.SetForms();
            UpdateStatblock();
            updateAddButtonVisibility();
            return;
        }
        if (typeof MonsterPresets !== "undefined") {
            var customPreset = MonsterPresets.getCustomPreset(slug);
            if (customPreset) {
                Object.assign(mon, customPreset);
                Populate();
                updateAddButtonVisibility();
                return;
            }
        }
        var source = (typeof MonsterPresets !== "undefined" && MonsterPresets.getPresetSource)
            ? MonsterPresets.getPresetSource(slug)
            : "srd";
        if (!source) source = "srd";
        var cacheKey = monsterPresetCache.cacheId(source, slug);
        var cached = monsterPresetCache.get(cacheKey);
        if (cached) {
            GetVariablesFunctions.SetPreset(cached);
            FormFunctions.SetForms();
            UpdateStatblock();
            updateAddButtonVisibility();
            return;
        }
        setPresetLoading(true);
        var detailUrl = source === "tob"
            ? "https://api.open5e.com/v1/monsters/" + encodeURIComponent(slug)
            : "https://api.open5e.com/v2/creatures/" + encodeURIComponent(slug) + "/";
        $.getJSON(detailUrl, function (jsonArr) {
            var preset = source === "tob" ? jsonArr : normalizeOpen5eV2Creature(jsonArr);
            monsterPresetCache.set(cacheKey, preset);
            GetVariablesFunctions.SetPreset(preset);
            FormFunctions.SetForms();
            UpdateStatblock();
            setPresetLoading(false);
            updateAddButtonVisibility();
        })
            .fail(function () {
                console.error("Failed to load preset.");
                setPresetLoading(false);
            });
    },

    RestoreDefaultPreset: function () {
        loadedFromFile = false;
        hideIdentityNote();
        var slugEl = document.getElementById("monster-select-slug");
        if (slugEl) slugEl.value = "default";
        if (typeof MonsterPresets !== "undefined" && MonsterPresets.getSelectInstance()) {
            MonsterPresets.getSelectInstance().setValue("");
        }
        GetVariablesFunctions.SetPreset(data.defaultPreset);
        FormFunctions.SetForms();
        UpdateStatblock();
        updateAddButtonVisibility();
    },

    AddCurrentAsPreset: function () {
        GetVariablesFunctions.GetAllVariables();
        var name = (mon.name || "").trim();
        if (!name) return;
        var slug = MonsterPresets.slugFromName(name);
        if (MonsterPresets.getCustomPreset(slug)) {
            if (!confirm('Overwrite custom preset "' + name + '"?'))
                return;
        }
        slug = MonsterPresets.addCustomPreset(SavedData.GetSerializableMon());
        if (slug) {
            loadedFromFile = false;
            var displayText = name + (mon.cr != null && mon.cr !== "" ? " (CR " + mon.cr + ")" : "") + " (custom)";
            MonsterPresets.setSelection(slug, displayText);
            updateAddButtonVisibility();
        }
    },

    // Adding items to lists

    AddSthrowInput: function () {
        // Insert, complying with standard stat order
        GetVariablesFunctions.AddSthrow($("#sthrows-input").val());

        // Display
        FormFunctions.MakeDisplayList("sthrows", true);
    },

    AddSkillInput: function (note) {
        // Insert Alphabetically
        GetVariablesFunctions.AddSkill($("#skills-input").val(), note);

        // Display
        FormFunctions.MakeDisplayList("skills", true);
    },

    AddDamageTypeInput: function (type) {
        // Insert normal damage alphabetically, then special damage alphabetically
        GetVariablesFunctions.AddDamageType($("#damagetypes-input").val(), type);

        // Display
        FormFunctions.MakeDisplayList("damage", true);
    },

    AddConditionInput: function () {
        // Insert alphabetically
        GetVariablesFunctions.AddCondition($("#conditions-input").val());

        // Display
        FormFunctions.MakeDisplayList("conditions", true);
    },

    AddLanguageInput: function (speaks) {
        // Insert alphabetically
        GetVariablesFunctions.AddLanguage($("#languages-input").val(), speaks);

        // Display
        FormFunctions.MakeDisplayList("languages", false);
    },

    // Change CR based on input dropdown
    InputCR: function () {
        mon.cr = $("#cr-input").val();
        mon.customCr = $("#custom-cr-input").val();
        mon.customProf = parseInt($("#custom-prof-input").val());
        FormFunctions.ChangeCRForm();
    },

    AddAbilityInput: function (arrName) {
        let abilityName = $("#abilities-name-input").val().trim(),
            abilityDesc = $("#abilities-desc-input").val().trim();

        if (abilityName.length == 0 || abilityDesc.length == 0)
            return;

        // Insert at end, or replace ability if it exists already
        GetVariablesFunctions.AddAbility(arrName, abilityName, abilityDesc, true);

        // Display
        FormFunctions.MakeDisplayList(arrName, false, true);

        // Clear forms
        $("#abilities-name-input").val("");
        $("#abilities-desc-input").val("");
    },

    // Reset legendary description to default
    LegendaryDescriptionDefaultInput: function () {
        GetVariablesFunctions.LegendaryDescriptionDefault();
        FormFunctions.SetLegendaryDescriptionForm();
    },

    // Reset mythic description to default
    MythicDescriptionDefaultInput: function () {
        GetVariablesFunctions.MythicDescriptionDefault();
        FormFunctions.SetMythicDescriptionForm();
    },

    // Reset lair description to default
    LairDescriptionDefaultInput: function () {
        GetVariablesFunctions.LairDescriptionDefault();
        FormFunctions.SetLairDescriptionForm();
        GetVariablesFunctions.LairDescriptionEndDefault();
        FormFunctions.SetLairDescriptionEndForm();
    },

    // Reset regional description to default
    RegionalDescriptionDefaultInput: function () {
        GetVariablesFunctions.RegionalDescriptionDefault();
        FormFunctions.SetRegionalDescriptionForm();
        GetVariablesFunctions.RegionalDescriptionEndDefault();
        FormFunctions.SetRegionalDescriptionEndForm();
    },

    AddCommonAbilityInput: function () {
        let commonAbility = data.commonAbilities[$("#common-ability-input").val()];
        if (commonAbility.desc) {
            $("#abilities-name-input").val(commonAbility.hasOwnProperty("realname") ? commonAbility.realname : commonAbility.name);
            $("#abilities-desc-input").val(commonAbility.desc);
            //$("#abilities-desc-input").val(StringFunctions.StringReplaceAll(commonAbility.desc, "[MON]", mon.name.toLowerCase()));
        }
    }
}

// Functions to get/set important variables
var GetVariablesFunctions = {
    // Get all Variables from forms
    GetAllVariables: function () {
        // Name and Type
        mon.name = $("#name-input").val().trim();
        mon.size = $("#size-input").val().toLowerCase();
        mon.type = $("#type-input").val();
        if (mon.type == "*")
            mon.type = $("#other-type-input").val();
        mon.tag = $("#tag-input").val().trim();
        mon.alignment = $("#alignment-input").val().trim();

        // Armor Class
        mon.armorName = $("#armor-input").val();
        mon.shieldBonus = $("#shield-input").prop("checked") ? 2 : 0;
        mon.natArmorBonus = parseInt($("#natarmor-input").val());
        mon.otherArmorDesc = $("#otherarmor-input").val();

        // Hit Points
        mon.hitDice = $("#hitdice-input").val();
        mon.hpText = $("#hp-text-input").val();
        mon.customHP = $("#custom-hp-input").prop("checked");

        // Speeds
        mon.speed = $("#speed-input").val();
        mon.burrowSpeed = $("#burrow-speed-input").val();
        mon.climbSpeed = $("#climb-speed-input").val();
        mon.flySpeed = $("#fly-speed-input").val();
        mon.hover = $("#hover-input").prop("checked");
        mon.swimSpeed = $("#swim-speed-input").val();
        mon.speedDesc = $("#custom-speed-prompt").val();
        mon.customSpeed = $("#custom-speed-input").prop("checked");

        // Stats	
        mon.strPoints = $("#str-input").val();
        mon.dexPoints = $("#dex-input").val();
        mon.conPoints = $("#con-input").val();
        mon.intPoints = $("#int-input").val();
        mon.wisPoints = $("#wis-input").val();
        mon.chaPoints = $("#cha-input").val();

        var initRaw = $("#initiative-bonus-input").val();
        if (initRaw == null || String(initRaw).trim() === "")
            mon.initiativeBonus = null;
        else {
            var initNum = parseInt(initRaw, 10);
            mon.initiativeBonus = isNaN(initNum) ? null : initNum;
        }

        // Senses
        mon.blindsight = $("#blindsight-input").val();
        mon.blind = $("#blindness-input").prop("checked");
        mon.darkvision = $("#darkvision-input").val();
        mon.tremorsense = $("#tremorsense-input").val();
        mon.truesight = $("#truesight-input").val();

        // Language
        mon.understandsBut = $("#understands-but-input").val();
        mon.telepathy = parseInt($("#telepathy-input").val());

        // Challenge Rating
        mon.cr = $("#cr-input").val();
        mon.customCr = $("#custom-cr-input").val();
        mon.customProf = parseInt($("#custom-prof-input").val());

        // Shortened Name
        mon.shortName = $("#short-name-input").val();
        mon.pluralName = $("#plural-name-input").val();

        // Legendaries
        mon.isLegendary = $("#is-legendary-input").prop("checked");
        if (mon.isLegendary)
            mon.legendariesDescription = $("#legendaries-descsection-input").val().trim();

        // Mythics
        mon.isMythic = $("#is-mythic-input").prop("checked");
        if (mon.isMythic)
            mon.mythicDescription = $("#mythic-descsection-input").val().trim();

        // Lair
        mon.isLair = $("#has-lair-input").prop("checked");
        if (mon.isLair) {
            mon.lairDescription = $("#lair-descsection-input").val().trim();
            mon.lairDescriptionEnd = $("#lair-end-descsection-input").val().trim();
        }

        // Regional
        mon.isRegional = $("#has-regional-input").prop("checked");
        if (mon.isRegional) {
            mon.regionalDescription = $("#regional-descsection-input").val().trim();
            mon.regionalDescriptionEnd = $("#regional-end-descsection-input").val().trim();
        }

        // One or two columns ?
        mon.doubleColumns = $("#2col-input").prop("checked");
    },

    // Get all variables from preset
    SetPreset: function (preset) {
        // Name and type
        mon.name = preset.name.trim();
        mon.size = preset.size.trim().toLowerCase();
        mon.type = preset.type.trim();
        mon.tag = preset.subtype.trim();
        mon.alignment = preset.alignment.trim();

        // Stats
        mon.strPoints = preset.strength;
        mon.dexPoints = preset.dexterity;
        mon.conPoints = preset.constitution;
        mon.intPoints = preset.intelligence;
        mon.wisPoints = preset.wisdom;
        mon.chaPoints = preset.charisma;
        mon.initiativeBonus = (typeof preset.initiativeBonus === "number" && !isNaN(preset.initiativeBonus))
            ? preset.initiativeBonus
            : (typeof preset.initiative_bonus === "number" && !isNaN(preset.initiative_bonus))
                ? preset.initiative_bonus
                : null;

        // CR
        mon.cr = preset.challenge_rating;
        mon.customCr = CrFunctions.GetString();
        mon.customProf = CrFunctions.GetProf();

        // Armor Class
        let armorAcData = preset.armor_class,
            armorDescData = preset.armor_desc ? preset.armor_desc.split(",") : null;

        // What type of armor do we have? If it doesn't match anything, use "other"
        mon.shieldBonus = 0;
        if (armorDescData) {
            mon.armorName = armorDescData[0];
            // If we have a shield and nothing else
            if (armorDescData.length == 1 && armorDescData[0].trim() == "shield") {
                mon.shieldBonus = 2;
                mon.armorName = "none";
            } else {
                // If we have a shield in addition to something else
                if (armorDescData.length > 1) {
                    if (armorDescData[1].trim() == "shield") {
                        mon.shieldBonus = 2;
                        mon.armorName = armorDescData[0];
                    }
                    // Or if it's just weird
                    else
                        armorDescData = [armorDescData.join(",")];
                }

                // Is it natural armor?
                if (mon.armorName == "natural armor") {
                    let natArmorBonusCheck = armorAcData - MathFunctions.GetAC("none");
                    if (natArmorBonusCheck > 0)
                        mon.natArmorBonus = natArmorBonusCheck;

                    // Weird edge case where the monster has a natural armor bonus of <= 0
                    else
                        mon.armorName = "other";
                }

                // Is it another type of armor we know?
                else if (data.armors.hasOwnProperty(armorDescData[0].trim()))
                    mon.armorName = armorDescData[0].trim();

                // Is it mage armor?
                else if (mon.armorName.includes("mage armor"))
                    mon.armorName = "mage armor";

                // We have no idea what this armor is
                else
                    mon.armorName = "other";
            }
        } else
            mon.armorName = (armorAcData == MathFunctions.GetAC("none") ? "none" : "other");

        // In case it's an unknown armor type
        if (mon.armorName == "other") {
            if (armorDescData)
                mon.otherArmorDesc = armorDescData[0].includes("(") ? armorDescData :
                    armorAcData + " (" + armorDescData + ")";
            else
                mon.otherArmorDesc = armorAcData + " (unknown armor type)";

            // Set the nat armor bonus for convenience- often the AC is for natural armor, but doesn't have it in the armor description
            let natArmorBonusCheck = armorAcData - MathFunctions.GetAC("none");

            if (natArmorBonusCheck > 0)
                mon.natArmorBonus = natArmorBonusCheck;
        } else
            mon.otherArmorDesc = armorAcData + (preset.armor_desc ? " (" + preset.armor_desc + ")" : "");

        // Hit Dice
        mon.hitDice = parseInt(preset.hit_dice.split("d")[0]);
        mon.hpText = mon.hitDice.toString();
        mon.customHP = false;

        // Speeds
        let GetSpeed = (speedList, speedType) => speedList.hasOwnProperty(speedType) ? parseInt(speedList[speedType]) : 0;

        mon.speed = GetSpeed(preset.speed, "walk");
        mon.burrowSpeed = GetSpeed(preset.speed, "burrow");
        mon.climbSpeed = GetSpeed(preset.speed, "climb");
        mon.flySpeed = GetSpeed(preset.speed, "fly");
        mon.swimSpeed = GetSpeed(preset.speed, "swim");
        mon.hover = preset.speed.hasOwnProperty("hover");

        if (preset.speed.hasOwnProperty("notes")) {
            mon.customSpeed = true;
            mon.speedDesc = preset.speed.walk + " ft. (" + preset.speed.notes + ")";
        } else {
            mon.customSpeed = false;
            mon.speedDesc = StringFunctions.GetSpeed();
        }

        // Saving Throws
        mon.sthrows = [];
        if (preset.strength_save)
            this.AddSthrow("str");
        if (preset.dexterity_save)
            this.AddSthrow("dex");
        if (preset.constitution_save)
            this.AddSthrow("con");
        if (preset.intelligence_save)
            this.AddSthrow("int");
        if (preset.wisdom_save)
            this.AddSthrow("wis");
        if (preset.charisma_save)
            this.AddSthrow("cha");

        // Skills
        mon.skills = [];
        if (preset.skills) {
            for (let index = 0; index < data.allSkills.length; index++) {
                let currentSkill = data.allSkills[index],
                    skillCheck = StringFunctions.StringReplaceAll(currentSkill.name.toLowerCase(), " ", "_");
                if (preset.skills[skillCheck]) {
                    let expectedExpertise = MathFunctions.PointsToBonus(mon[currentSkill.stat + "Points"]) + Math.ceil(CrFunctions.GetProf() * 1.5),
                        skillVal = preset.skills[skillCheck];
                    this.AddSkill(data.allSkills[index].name, (skillVal >= expectedExpertise ? " (ex)" : null));
                }
            }
        }

        // Conditions
        mon.conditions = [];
        let conditionsPresetArr = ArrayFunctions.FixPresetArray(preset.condition_immunities);
        for (let index = 0; index < conditionsPresetArr.length; index++)
            this.AddCondition(conditionsPresetArr[index]);

        // Damage Types
        mon.damagetypes = [];
        mon.specialdamage = [];
        this.AddPresetDamage(preset.damage_vulnerabilities, "v");
        this.AddPresetDamage(preset.damage_resistances, "r");
        this.AddPresetDamage(preset.damage_immunities, "i");

        // Languages
        mon.languages = [];
        mon.telepathy = 0;
        mon.understandsBut = "";
        if (preset.languages.includes("understands")) {
            let speaksUnderstandsArr = preset.languages.split("understands"),
                speaks = speaksUnderstandsArr[0].length > 0 ? speaksUnderstandsArr[0].trim().split(",") : [],
                understands = speaksUnderstandsArr[1].split(" but "),
                understandsLangs = understands[0].replace(", and ", ",").replace(" and ", ",").split(","),
                understandsBut = understands.length > 1 ? understands[1].trim() : "";

            for (let index = 0; index < speaks.length; index++)
                this.AddLanguage(speaks[index], true);
            for (let index = 0; index < understandsLangs.length; index++)
                this.AddLanguage(understandsLangs[index], false);

            if (understandsBut.toLowerCase().includes("telepathy")) {
                mon.telepathy = parseInt(understandsBut.replace(/\D/g, ''));
                understandsBut = understandsBut.substr(0, understandsBut.lastIndexOf(","));
            }
            mon.understandsBut = understandsBut;
        }
        else {
            let languagesPresetArr = preset.languages.split(",");
            for (let index = 0; index < languagesPresetArr.length; index++) {
                let languageName = languagesPresetArr[index].trim();
                languageName.toLowerCase().includes("telepathy") ?
                    mon.telepathy = parseInt(languageName.replace(/\D/g, '')) :
                    this.AddLanguage(languageName, true);
            }
        }

        // Senses
        mon.blindsight = 0;
        mon.blind = false;
        mon.darkvision = 0;
        mon.tremorsense = 0;
        mon.truesight = 0;
        let sensesPresetArr = preset.senses.split(",");
        for (let index = 0; index < sensesPresetArr.length; index++) {
            let senseString = sensesPresetArr[index].trim().toLowerCase(),
                senseName = senseString.split(" ")[0],
                senseDist = StringFunctions.GetNumbersOnly(senseString);
            switch (senseName) {
                case "blindsight":
                    mon.blindsight = senseDist;
                    mon.blind = senseString.toLowerCase().includes("blind beyond");
                    break;
                case "darkvision":
                    mon.darkvision = senseDist;
                    break;
                case "tremorsense":
                    mon.tremorsense = senseDist;
                    break;
                case "truesight":
                    mon.truesight = senseDist;
                    break;
            }
        }

        // This
        mon.shortName = "";
        mon.pluralName = "";

        // Legendary?
        mon.isLegendary = Array.isArray(preset.legendary_actions);
        if (preset.legendary_desc == null || preset.legendary_desc.length == 0)
            this.LegendaryDescriptionDefault();
        else
            mon.legendariesDescription = preset.legendary_desc;
        FormFunctions.SetLegendaryDescriptionForm();

        // Mythic?
        mon.isMythic = Array.isArray(preset.mythic_actions);
        if (preset.mythicy_desc == null || preset.mythic_desc.length == 0)
            this.MythicDescriptionDefault();
        else
            mon.legendariesDescription = preset.mythic_desc;
        FormFunctions.SetMythicDescriptionForm();

        // Lair?
        mon.isLair = Array.isArray(preset.lair_actions);
        if (preset.lair_desc == null || preset.lair_desc.length == 0) {
            this.LairDescriptionDefault();
            this.LairDescriptionEndDefault();
        }
        else {
            mon.lairDescription = preset.lair_desc;
            mon.lairDescriptionEnd = preset.lair_desc_end;
        }
        FormFunctions.SetLairDescriptionForm();

        // Regional Effects?
        mon.isRegional = Array.isArray(preset.regional_actions);
        if (preset.regional_desc == null || preset.regional_desc.length == 0) {
            this.RegionalDescriptionDefault();
            this.RegionalDescriptionEndDefault();
        }
        else {
            mon.regionalDescription = preset.regional_desc;
            mon.regionalDescriptionEnd = preset.regional_desc_end;
        }
        FormFunctions.SetRegionalDescriptionForm();
        FormFunctions.SetRegionalDescriptionEndForm();

        // Abilities
        mon.abilities = [];
        mon.actions = [];
        mon.bonusActions = [];
        mon.reactions = [];
        mon.legendaries = [];
        mon.mythics = []
        mon.lairs = [];
        mon.regionals = [];
        let abilitiesPresetArr = preset.special_abilities,
            actionsPresetArr = preset.actions,
            bonusActionsPresetArr = preset.bonusActions,
            reactionsPresetArr = preset.reactions,
            legendariesPresetArr = preset.legendary_actions,
            mythicPresetArr = preset.mythic_actions,
            lairsPresetArr = preset.lair_actions,
            regionalsPresetArr = preset.regional_actions;

        let self = this,
            AbilityPresetLoop = function (arr, name) {
                if (Array.isArray(arr)) {
                    for (let index = 0; index < arr.length; index++)
                        self.AddAbilityPreset(name, arr[index]);
                }
            }

        AbilityPresetLoop(abilitiesPresetArr, "abilities");
        AbilityPresetLoop(actionsPresetArr, "actions");
        AbilityPresetLoop(bonusActionsPresetArr, "bonusActions");
        AbilityPresetLoop(reactionsPresetArr, "reactions");
        if (mon.isLegendary)
            AbilityPresetLoop(legendariesPresetArr, "legendaries");
        if (mon.isMythic)
            AbilityPresetLoop(mythicPresetArr, "mythics");
        if (mon.isLair)
            AbilityPresetLoop(lairsPresetArr, "lairs");
        if (mon.isRegional)
            AbilityPresetLoop(regionalsPresetArr, "regionals");

        mon.separationPoint = undefined; // This will make the separation point be automatically calculated in UpdateStatblock
        separationPointManual = false;
    },

    // Add stuff to arrays

    AddSthrow: function (sthrowName) {
        if (!sthrowName) return;
        let sthrowData = ArrayFunctions.FindInList(data.stats, sthrowName),
            inserted = false;
        if (sthrowData == null) return;

        // Non-alphabetical ordering
        for (let index = 0; index < mon.sthrows.length; index++) {
            if (mon.sthrows[index].name == sthrowName) return;
            if (mon.sthrows[index].order > sthrowData.order) {
                mon.sthrows.splice(index, 0, sthrowData)
                inserted = true;
                break;
            }
        }
        if (!inserted)
            mon.sthrows.push(sthrowData);
    },

    AddSkill: function (skillName, note) {
        let skillData = ArrayFunctions.FindInList(data.allSkills, skillName);
        if (skillData == null) return;

        let skill = {
            "name": skillData.name,
            "stat": skillData.stat
        };
        if (note)
            skill["note"] = note;
        ArrayFunctions.ArrayInsert(mon.skills, skill, true);
    },

    AddDamageType: function (damageName, type) {
        let special = false,
            note;
        if (!data.allNormalDamageTypes.includes(damageName.toLowerCase())) {
            special = true;
            if (damageName == "*") {
                damageName = $("#other-damage-input").val().trim();
                if (damageName.length == 0)
                    return;
            }
        }
        note = type == 'v' ? " (Vulnerable)" : type == 'i' ? " (Immune)" : " (Resistant)";
        ArrayFunctions.ArrayInsert(mon[special ? "specialdamage" : "damagetypes"], {
            "name": damageName,
            "note": note,
            "type": type
        }, true);
    },

    AddPresetDamage: function (string, type) {
        if (string.length == 0) return;
        let arr = string.split(";");
        if (arr[0].toLowerCase().includes("magic"))
            this.AddDamageType(arr[0].trim(), type);
        else {
            let normalArr = arr[0].split(",");
            for (let index = 0; index < normalArr.length; index++)
                this.AddDamageType(normalArr[index].trim(), type);
            for (let index = 1; index < arr.length; index++)
                this.AddDamageType(arr[index].trim(), type);
        }
    },

    AddCondition: function (conditionName) {
        ArrayFunctions.ArrayInsert(mon.conditions, {
            "name": conditionName
        }, true);
    },

    AddLanguage: function (languageName, speaks) {
        if (languageName == "") return;
        if (languageName == "*") {
            languageName = $("#other-language-input").val().trim();
            if (languageName.length == 0) return;
        }
        if (mon.languages.length > 0) {
            if (languageName.toLowerCase() == "all" || mon.languages[0].name.toLowerCase() == "all")
                mon.languages = [];
        }
        ArrayFunctions.ArrayInsert(mon.languages, {
            "name": languageName.trim(),
            "speaks": speaks
        }, true);
    },


    // Add abilities, actions, bonus actions, reactions, legendary actions, etc

    AddAbility: function (arrName, abilityName, abilityDesc) {
        let arr = mon[arrName];
        ArrayFunctions.ArrayInsert(arr, {
            "name": abilityName.trim(),
            "desc": abilityDesc.trim()
        }, false);
    },

    AddAbilityPreset: function (arrName, ability) {
        let abilityName = ability.name.trim(),
            abilityDesc = ability.desc;
        if (Array.isArray(abilityDesc))
            abilityDesc = abilityDesc.join("\n");
        abilityDesc = abilityDesc.trim();

        // In case of spellcasting
        if (arrName == "abilities" && abilityName.toLowerCase().includes("spellcasting") && abilityDesc.includes("\n")) {
            abilityDesc = abilityDesc.split("\u2022").join(""), // Remove bullet points
                spellcastingAbility =
                abilityDesc.toLowerCase().includes("intelligence") ? "INT" :
                    abilityDesc.toLowerCase().includes("wisdom") ? "WIS" :
                        abilityDesc.toLowerCase().includes("charisma") ? "CHA" : null;

            if (spellcastingAbility != null) {
                abilityDesc = abilityDesc
                    .replace(/DC \d+/g.exec(abilityDesc), "DC [" + spellcastingAbility + " SAVE]")
                    .replace(/[\+\-]\d+ to hit/g.exec(abilityDesc), "[" + spellcastingAbility + " ATK] to hit");
            }

            // For hag covens
            let postDesc = "";
            if (abilityName.toLowerCase().includes("shared spellcasting")) {
                let lastLineBreak = abilityDesc.lastIndexOf("\n\n");
                postDesc = abilityDesc.substr(lastLineBreak).trim();
                abilityDesc = abilityDesc.substring(0, lastLineBreak);
            }

            let firstLineBreak = abilityDesc.indexOf("\n");
            spellcastingDesc = abilityDesc.substr(0, firstLineBreak).trim();
            spellcastingSpells = abilityDesc.substr(firstLineBreak).trim();

            spellsArr = spellcastingSpells.split("\n");
            for (let index = 0; index < spellsArr.length; index++) {
                let string = spellsArr[index],
                    splitString = string.split(":");
                if (splitString.length < 2) continue;
                let newString = splitString[1];
                newString = StringFunctions.StringReplaceAll(newString, "(", "_(");
                newString = StringFunctions.StringReplaceAll(newString, ")", ")_");

                spellsArr[index] = " " + splitString[0].trim() + ": _" + newString.trim() + "_";
            }

            spellcastingSpells = spellsArr.join("\n>");

            abilityDesc = spellcastingDesc + "\n\n\n>" + spellcastingSpells;

            // For hag covens
            if (postDesc.length > 0)
                abilityDesc += "\n\n" + postDesc;
        }

        // In case of attacks
        if (arrName == "actions" && abilityDesc.toLowerCase().includes("attack")) {
            // Italicize the correct parts of attack-type actions
            let lowercaseDesc = abilityDesc.toLowerCase();
            for (let index = 0; index < data.attackTypes.length; index++) {
                let attackType = data.attackTypes[index];
                if (lowercaseDesc.includes(attackType)) {
                    let indexOfStart = lowercaseDesc.indexOf(attackType),
                        indexOfHit = lowercaseDesc.indexOf("hit:");
                    if (indexOfStart != 0) break;
                    abilityDesc = "_" + abilityDesc.slice(0, attackType.length) + "_" + abilityDesc.slice(attackType.length, indexOfHit) + "_" + abilityDesc.slice(indexOfHit, indexOfHit + 4) + "_" + abilityDesc.slice(indexOfHit + 4);
                    break;
                }
            }
        }

        if (abilityName.length != 0 && abilityDesc.length != 0)
            this.AddAbility(arrName, abilityName, abilityDesc);
    },

    // Return the default legendary description
    LegendaryDescriptionDefault: function () {
        mon.legendariesDescription = "The " + mon.name.toLowerCase() + " can take 3 legendary actions, choosing from the options below. Only one legendary action option can be used at a time and only at the end of another creature's turn. The " + mon.name.toLowerCase() + " regains spent legendary actions at the start of its turn.";
    },

    // Return the default mythic description
    MythicDescriptionDefault: function () {
        mon.mythicDescription = "If the " + mon.name.toLowerCase() + "'s mythic trait is active, it can use the options below as legendary actions for 1 hour after using {Some Ability}.";
    },

    // Return the default lair description
    LairDescriptionDefault: function () {
        mon.lairDescription = "When fighting inside its lair, the " + mon.name.toLowerCase() + " can invoke the ambient magic to take lair actions. On initiative count 20 (losing initiative ties), the " + mon.name.toLowerCase() + " can take one lair action to cause one of the following effects:";
    },

    // Return the default lair end description
    LairDescriptionEndDefault: function () {
        mon.lairDescriptionEnd = "The " + mon.name.toLowerCase() + " can't repeat an effect until they have all been used, and it can't use the same effect two rounds in a row.";
    },

    // Return the default regional description
    RegionalDescriptionDefault: function () {
        mon.regionalDescription = "The region containing the " + mon.name.toLowerCase() + "'s lair is warped by the creature's presence, which creates one or more of the following effects:";
    },

    // Return the default regional end description
    RegionalDescriptionEndDefault: function () {
        mon.regionalDescriptionEnd = "If the " + mon.name.toLowerCase() + " dies, the first two effects fade over the course of 3d10 days.";
    }
}

// Functions that return a string
var StringFunctions = {
    // Add a + if the ability bonus is non-negative
    BonusFormat: (stat) => stat >= 0 ? "+" + stat : stat,

    // Get the string displayed for the monster's AC
    GetArmorData: function () {
        if (mon.armorName == "other")
            return mon.otherArmorDesc;
        if (mon.armorName == "mage armor") {
            let mageAC = MathFunctions.GetAC(mon.armorName);
            return mageAC + " (" + (mon.shieldBonus > 0 ? "shield, " : "") + (mageAC + 3) + " with _mage armor_)";
        }
        if (mon.armorName == "none")
            return MathFunctions.GetAC(mon.armorName) + (mon.shieldBonus > 0 ? " (shield)" : "");
        return this.GetArmorString(mon.armorName, MathFunctions.GetAC(mon.armorName));
    },

    // Add a shield to the string if the monster has one
    GetArmorString: function (name, ac) {
        if (!name)
            return mon.shieldBonus > 0 ? ac + " (shield)" : String(ac);
        if (mon.shieldBonus > 0)
            return ac + " (" + name + ", shield)";
        return ac + " (" + name + ")"
    },

    // Get the string displayed for the monster's HP
    GetHP: function () {
        if (mon.customHP)
            return mon.hpText;
        let conBonus = MathFunctions.PointsToBonus(mon.conPoints);
        hitDieSize = data.sizes[mon.size].hitDie,
            avgHP = Math.floor(mon.hitDice * ((hitDieSize + 1) / 2)) + (mon.hitDice * conBonus);
        if (conBonus > 0)
            return avgHP + " (" + mon.hitDice + "d" + hitDieSize + " + " + (mon.hitDice * conBonus) + ")";
        if (conBonus == 0)
            return avgHP + " (" + mon.hitDice + "d" + hitDieSize + ")";
        return Math.max(avgHP, 1) + " (" + mon.hitDice + "d" + hitDieSize + " - " + -(mon.hitDice * conBonus) + ")";
    },

    GetSpeed: function () {
        if (mon.customSpeed)
            return mon.speedDesc;
        let speedsDisplayArr = [mon.speed + " ft."];
        if (mon.burrowSpeed > 0) speedsDisplayArr.push("burrow " + mon.burrowSpeed + " ft.");
        if (mon.climbSpeed > 0) speedsDisplayArr.push("climb " + mon.climbSpeed + " ft.");
        if (mon.flySpeed > 0) speedsDisplayArr.push("fly " + mon.flySpeed + " ft." + (mon.hover ? " (hover)" : ""));
        if (mon.swimSpeed > 0) speedsDisplayArr.push("swim " + mon.swimSpeed + " ft.");
        return speedsDisplayArr.join(", ")
    },

    GetSenses: function () {
        let sensesDisplayArr = [];
        if (mon.blindsight > 0) sensesDisplayArr.push("blindsight " + mon.blindsight + " ft." + (mon.blind ? " (blind beyond this radius)" : ""));
        if (mon.darkvision > 0) sensesDisplayArr.push("darkvision " + mon.darkvision + " ft.");
        if (mon.tremorsense > 0) sensesDisplayArr.push("tremorsense " + mon.tremorsense + " ft.");
        if (mon.truesight > 0) sensesDisplayArr.push("truesight " + mon.truesight + " ft.");

        // Passive Perception
        let ppData = ArrayFunctions.FindInList(mon.skills, "Perception"),
            pp = 10 + MathFunctions.PointsToBonus(mon.wisPoints);
        if (ppData != null)
            pp += CrFunctions.GetProf() * (ppData.hasOwnProperty("note") ? 2 : 1);
        sensesDisplayArr.push("passive Perception " + (mon.sourcePassivePerception != null ? mon.sourcePassivePerception : pp));
        return sensesDisplayArr.join(", ");
    },

    GetPropertiesDisplayArr: function () {
        // Properties
        let propertiesDisplayArr = [],
            sthrowsDisplayArr = [],
            skillsDisplayArr = [],
            conditionsDisplayArr = [],
            languageDisplayArr = [],
            vulnerableDisplayString = "",
            resistantDisplayString = "",
            immuneDisplayString = "";

        // Saving Throws
        for (let index = 0; index < mon.sthrows.length; index++) {
            let name = mon.sthrows[index].name;
            let imported = mon.sourceSaveBonuses && mon.sourceSaveBonuses[name];
            sthrowsDisplayArr.push(StringFunctions.StringCapitalize(name) + " " +
                StringFunctions.BonusFormat(imported != null ? imported :
                    MathFunctions.PointsToBonus(mon[name + "Points"]) + CrFunctions.GetProf()));
        }

        // Skills
        for (let index = 0; index < mon.skills.length; index++) {
            let skillData = mon.skills[index];
            let imported = mon.sourceSkillBonuses && mon.sourceSkillBonuses[skillData.name];
            skillsDisplayArr.push(StringFunctions.StringCapitalize(skillData.name) + " " +
                StringFunctions.BonusFormat(imported != null ? imported :
                    MathFunctions.PointsToBonus(mon[skillData.stat + "Points"]) + CrFunctions.GetProf() * (skillData.hasOwnProperty("note") ? 2 : 1)));
        }

        // Damage Types (It's not pretty but it does its job)
        let vulnerableDisplayArr = [],
            resistantDisplayArr = [],
            immuneDisplayArr = [],
            vulnerableDisplayArrSpecial = [],
            resistantDisplayArrSpecial = [],
            immuneDisplayArrSpecial = [];
        for (let index = 0; index < mon.damagetypes.length; index++) {
            let typeId = mon.damagetypes[index].type;
            (typeId == "v" ? vulnerableDisplayArr : typeId == "i" ? immuneDisplayArr : resistantDisplayArr).push(mon.damagetypes[index].name)
        }
        for (let index = 0; index < mon.specialdamage.length; index++) {
            let typeId = mon.specialdamage[index].type,
                arr = typeId == "v" ? vulnerableDisplayArrSpecial : typeId == "i" ? immuneDisplayArrSpecial : resistantDisplayArrSpecial;
            arr.push(mon.specialdamage[index].name)
        }
        vulnerableDisplayString = StringFunctions.ConcatUnlessEmpty(vulnerableDisplayArr.join(", "), vulnerableDisplayArrSpecial.join("; "), "; ").toLowerCase();
        resistantDisplayString = StringFunctions.ConcatUnlessEmpty(resistantDisplayArr.join(", "), resistantDisplayArrSpecial.join("; "), "; ").toLowerCase();
        immuneDisplayString = StringFunctions.ConcatUnlessEmpty(immuneDisplayArr.join(", "), immuneDisplayArrSpecial.join("; "), "; ").toLowerCase();

        // Condition Immunities
        for (let index = 0; index < mon.conditions.length; index++)
            conditionsDisplayArr.push(mon.conditions[index].name.toLowerCase());

        // Senses
        sensesDisplayString = StringFunctions.GetSenses();

        // Languages
        let speaksLanguages = [], understandsLanguages = [];
        for (let index = 0; index < mon.languages.length; index++) {
            let language = mon.languages[index];
            if (language.speaks || language.speaks == undefined)
                speaksLanguages.push(language);
            else
                understandsLanguages.push(language);
        }
        for (let index = 0; index < speaksLanguages.length; index++)
            languageDisplayArr.push(speaksLanguages[index].name);

        if (understandsLanguages.length > 0) {
            if (understandsLanguages.length > 1) {
                if (understandsLanguages.length > 2) {
                    languageDisplayArr.push("understands " + understandsLanguages[0].name);
                    for (let index = 1; index < understandsLanguages.length; index++)
                        languageDisplayArr.push(understandsLanguages[index].name);
                    languageDisplayArr[languageDisplayArr.length - 1] = " and " + languageDisplayArr[languageDisplayArr.length - 1];
                }
                else
                    languageDisplayArr.push("understands " + understandsLanguages[0].name + " and " + understandsLanguages[1].name);
            }
            else
                languageDisplayArr.push("understands " + understandsLanguages[0].name);
            if (mon.understandsBut && mon.understandsBut.trim().length > 0)
                languageDisplayArr[languageDisplayArr.length - 1] += " but " + mon.understandsBut.trim();
        }

        if (mon.telepathy > 0)
            languageDisplayArr.push("telepathy " + mon.telepathy + " ft.");
        else if (languageDisplayArr.length == 0)
            languageDisplayArr.push("&mdash;");

        // Add all that to the array
        let pushArr = (name, arr) => {
            if (arr.length > 0) propertiesDisplayArr.push({
                "name": name,
                "arr": arr
            })
        };
        pushArr("Saving Throws", sthrowsDisplayArr);
        pushArr("Skills", skillsDisplayArr);
        pushArr("Damage Vulnerabilities", vulnerableDisplayString);
        pushArr("Damage Resistances", resistantDisplayString);
        pushArr("Damage Immunities", immuneDisplayString);
        pushArr("Condition Immunities", conditionsDisplayArr);
        pushArr("Senses", sensesDisplayString);
        pushArr("Languages", languageDisplayArr);

        return propertiesDisplayArr;
    },

    // Add italics, indents, and newlines
    FormatString: function (string, isBlock) {
        if (typeof string != "string")
            return string;

        // Complicated regex stuff to add indents
        if (isBlock) {
            let execArr, newlineArr = [],
                regExp = new RegExp("(\r\n|\r|\n)+", "g");
            while ((execArr = regExp.exec(string)) !== null)
                newlineArr.push(execArr);
            let index = newlineArr.length - 1;
            while (index >= 0) {
                let newlineString = newlineArr[index],
                    reverseIndent = (string[newlineString.index + newlineString[0].length] == ">");

                string = this.StringSplice(string, newlineString.index, newlineString[0].length + (reverseIndent ? 1 : 0),
                    "</div>" + (newlineString[0].length > 1 ? "<br>" : "") + (reverseIndent ? "<div class='reverse-indent'>" : "<div class='indent'>"));

                index--;
            }
        }

        // Italics and bold
        string = this.FormatStringHelper(string, "_", "<i>", "</i>")
        string = this.FormatStringHelper(string, "**", "<b>", "</b>")
        return string;
    },

    // FormatString helper function
    FormatStringHelper: function (string, target, startTag, endTag) {
        while (string.includes(target)) {
            let startIndex = string.indexOf(target);
            string = this.StringSplice(string, startIndex, target.length, startTag);
            let endIndex = string.indexOf(target, startIndex + target.length);
            if (endIndex < 0)
                return string + endTag;
            string = this.StringSplice(string, endIndex, target.length, endTag);
        }
        return string;
    },

    // HTML strings

    MakePropertyHTML: function (property, firstLine) {
        if (property.arr.length == 0) return "";
        let htmlClass = firstLine ? "property-line first" : "property-line",
            arr = Array.isArray(property.arr) ? property.arr.join(", ") : property.arr;
        return "<div class=\"" + htmlClass + "\"><div><h4>" + StringFunctions.RemoveHtmlTags(property.name) + "</h4> <p>" + StringFunctions.RemoveHtmlTags(this.FormatString(arr, false)) + "</p></div></div><!-- property line -->"
    },

    MakeTraitHTML: function (name, description) {
        return "<div class=\"property-block\"><div><h4>" + StringFunctions.RemoveHtmlTags(name) + ".</h4><p> " + this.FormatString(StringFunctions.RemoveHtmlTags(description), true) + "</p></div></div> <!-- property block -->";
    },

    MakeTraitHTMLLegendary: function (name, description) {
        return "<div class=\"property-block reverse-indent legendary\"><div><h4>" + StringFunctions.RemoveHtmlTags(name) + ".</h4><p> " + this.FormatString(StringFunctions.RemoveHtmlTags(description), true) + "</p></div></div> <!-- property block -->";
    },

    MakeTraitHTMLLairRegional: function (name, description) {
        return "<div class=\"property-block lairregional\"><div><li>" + this.FormatString(StringFunctions.RemoveHtmlTags(description), true) + "</li></div></div> <!-- property block -->";
    },

    // General string operations

    ConcatUnlessEmpty(item1, item2, joinString = ", ") {
        return item1.length > 0 ?
            item2.length > 0 ? item1 + joinString + item2 :
                item1 : item2.length > 0 ? item2 : "";
    },

    StringSplice: (string, index, remove, insert = "") => string.slice(0, index) + insert + string.slice(index + remove),

    StringReplaceAll: (string, find, replacement) => string.split(find).join(replacement),

    StringCapitalize: (string) => string[0].toUpperCase() + string.substr(1),

    GetNumbersOnly: (string) => parseInt(string.replace(/\D/g, '')),

    RemoveHtmlTags(string) {
        if (typeof (string) != "string")
            return string;
        return StringFunctions.StringReplaceAll(string, '<', "&lt;")
    },

    GetInitiativeDisplay: function () {
        var bonus = MathFunctions.GetInitiativeBonus();
        return this.BonusFormat(bonus) + " (" + (10 + bonus) + ")";
    }
}

// Math functions
var MathFunctions = {
    Clamp: (num, min, max) => Math.min(Math.max(num, min), max),

    // Compute ability bonuses based on ability scores
    PointsToBonus: (points) => Math.floor(points / 2) - 5,

    // Compute armor class
    GetAC: function (armorNameCheck) {
        let armor = data.armors[armorNameCheck],
            dexBonus = MathFunctions.PointsToBonus(mon.dexPoints);
        if (armor) {
            if (armor.type == "light") return armor.ac + dexBonus + mon.shieldBonus;
            if (armor.type == "medium") return armor.ac + Math.min(dexBonus, 2) + mon.shieldBonus;
            if (armor.type == "heavy") return armor.ac + mon.shieldBonus;
            if (armorNameCheck == "natural armor") return 10 + dexBonus + mon.natArmorBonus + mon.shieldBonus;
            if (armorNameCheck == "other") return "other";
        }
        return 10 + dexBonus + mon.shieldBonus;
    },

    GetInitiativeBonusAuto: function () {
        var dex = this.PointsToBonus(Number(mon.dexPoints));
        var edition = (typeof MonsterPresets !== "undefined" && MonsterPresets.getEdition)
            ? MonsterPresets.getEdition() : "2024";
        if (edition === "2024")
            return dex + Number(CrFunctions.GetProf() || 0);
        return dex;
    },

    GetInitiativeBonus: function () {
        if (typeof mon.initiativeBonus === "number" && !isNaN(mon.initiativeBonus))
            return mon.initiativeBonus;
        return this.GetInitiativeBonusAuto();
    },
}

// These don't really fit anywhere else
var CrFunctions = {
    // Normalize CR so data.crs lookup works (e.g. 0.25 -> "1/4"). data.crs uses string keys.
    getCrKey: function () {
        var cr = mon.cr;
        if (cr == null || cr === "" || cr === "*") return cr;
        if (typeof data === "undefined" || !data.crs) return cr;
        if (data.crs[cr] != null) return cr;
        var n = typeof cr === "number" ? cr : parseFloat(cr);
        if (n === 0) return "0";
        if (n === 0.125) return "1/8";
        if (n === 0.25) return "1/4";
        if (n === 0.5) return "1/2";
        if (Number.isInteger(n) && n >= 1 && n <= 30) return String(n);
        return cr;
    },

    GetProf: function () {
        if (mon.cr == "*")
            return mon.customProf;
        var crKey = this.getCrKey();
        var entry = data && data.crs ? data.crs[crKey] : null;
        return entry ? entry.prof : (typeof mon.customProf === "number" ? mon.customProf : 2);
    },

    GetString: function () {
        if (mon.cr == "*")
            return mon.customCr.trim();
        var crKey = this.getCrKey();
        var entry = data && data.crs ? data.crs[crKey] : null;
        return entry ? (crKey + " (" + entry.xp + " XP)") : (mon.cr + " (?? XP)");
    }
}

// Array functions
var ArrayFunctions = {
    ArrayInsert: function (arr, element, alphabetSort) {
        let lowercaseElement = element.name.toLowerCase();
        for (let index = 0; index < arr.length; index++) {
            let lowercaseIndex = arr[index].name.toLowerCase();
            if (alphabetSort && lowercaseIndex > lowercaseElement) {
                arr.splice(index, 0, element)
                return;
            }
            if (lowercaseIndex == lowercaseElement) {
                arr.splice(index, 1, element)
                return;
            }
        }
        arr.push(element);
    },

    FindInList: function (arr, name) {
        let lowercaseName = name.toLowerCase();
        for (let index = 0; index < arr.length; index++) {
            if (arr[index].name.toLowerCase() == lowercaseName)
                return arr[index];
        }
        return null;
    },

    // Take a string representing an array from a preset and turn it into a normal array
    FixPresetArray: function (string) {
        let arr = string.split(","),
            returnArr = [];
        for (let index = 0; index < arr.length; index++) {
            let name = arr[index].trim();
            if (name.length > 0)
                returnArr.push(name);
        }
        return returnArr;
    }
}

// --- Monster presets: Open5e API + local custom catalog (file + localStorage), with offline fallback ---
// Tome of Beasts is third-party data (Kobold Press) via Open5e; may be subject to future removal or licensing changes.
var MonsterPresets = (function () {
    var CACHE_TTL_MS = 7 * 24 * 60 * 60 * 1000; // 7 days
    var CUSTOM_STORAGE_KEY = "statblock-custom-presets";
    var EDITION_STORAGE_KEY = "statblock-rules-edition";
    var TOB_URL = "https://api.open5e.com/v1/monsters/?format=json&fields=slug,name,challenge_rating&limit=1000&document__slug=tob";

    var customMonsterCatalog = {};
    var customMonsterCatalogLoaded = false;
    var bundledMonsterCatalog = {};
    var bundledCatalogErrors = [];
    var importedMonsterCatalog = {};
    var importedCatalogLoad = null;
    var slugToSourceMap = {};

    function getEdition() {
        try {
            var v = localStorage.getItem(EDITION_STORAGE_KEY);
            if (v === "2014" || v === "2024") return v;
        } catch (e) { /* ignore */ }
        return "2024";
    }

    function setEdition(edition) {
        if (edition !== "2014" && edition !== "2024") return getEdition();
        try { localStorage.setItem(EDITION_STORAGE_KEY, edition); } catch (e) { /* ignore */ }
        return edition;
    }

    function listCacheKey(edition) {
        return "open5e-monster-list-" + (edition || getEdition());
    }

    function srdDocumentKey(edition) {
        return (edition || getEdition()) === "2014" ? "srd-2014" : "srd-2024";
    }

    function srdListUrl(edition) {
        var doc = srdDocumentKey(edition);
        return "https://api.open5e.com/v2/creatures/?document__key__in=" + encodeURIComponent(doc) +
            "&fields=key,name,challenge_rating&limit=100";
    }

    function srdSectionLabel(edition) {
        return (edition || getEdition()) === "2014"
            ? "-SRD 5.1 (5e)-"
            : "-SRD 5.2 (5.5e)-";
    }

    function syncEditionToggleUi() {
        var edition = getEdition();
        var btn5e = document.getElementById("edition-5e-btn");
        var btn55e = document.getElementById("edition-55e-btn");
        if (btn5e) btn5e.setAttribute("aria-pressed", edition === "2014" ? "true" : "false");
        if (btn55e) btn55e.setAttribute("aria-pressed", edition === "2024" ? "true" : "false");
    }

    function onEditionChange(edition) {
        if (edition !== "2014" && edition !== "2024") return;
        if (edition === getEdition()) {
            syncEditionToggleUi();
            return;
        }
        setEdition(edition);
        syncEditionToggleUi();
        // Refresh list only — do not overwrite the currently edited statblock.
        if (monsterSelectInstance) {
            monsterSelectInstance.clear(true);
            monsterSelectInstance.clearOptions();
        }
        var slugEl = document.getElementById("monster-select-slug");
        if (slugEl) slugEl.value = "";
        loadMonsterList(true);
    }

    function getCustomFromStorage() {
        try {
            var raw = localStorage.getItem(CUSTOM_STORAGE_KEY);
            if (!raw) return {};
            var parsed = JSON.parse(raw);
            return parsed && typeof parsed === "object" ? parsed : {};
        } catch (e) {
            return {};
        }
    }

    function getCustomMonsters() {
        return Object.assign(Object.create(null), customMonsterCatalog, importedMonsterCatalog,
            bundledMonsterCatalog, getCustomFromStorage());
    }

    function catalogDisplayName(filename) {
        return String(filename).trim().replace(/\.json$/i, "");
    }

    function validateCatalog(catalog) {
        if (!catalog || catalog.format !== "statblock-forge/5etools-catalog/v1" ||
            !catalog.monsters || typeof catalog.monsters !== "object" || Array.isArray(catalog.monsters))
            throw new Error("Expected a Statblock Forge catalog exported by the 5etools userscript.");
        var entries = Object.entries(catalog.monsters);
        if (!entries.length || (catalog.count != null && catalog.count !== entries.length))
            throw new Error("Catalog count does not match its monster records.");
        var validated = Object.create(null);
        entries.forEach(function (pair) {
            var slug = pair[0], monster = pair[1];
            if (!/^[a-z0-9-]+$/.test(slug) || !monster || typeof monster.name !== "string" ||
                !Array.isArray(monster.actions) || !Array.isArray(monster.abilities) ||
                !monster.hpText || !monster.otherArmorDesc)
                throw new Error("Invalid monster preset: " + slug);
            validated[slug] = monster;
        });
        return validated;
    }

    async function loadBundledCatalogs() {
        bundledCatalogErrors = [];
        var index;
        try {
            index = await $.getJSON("js/JSON/monster-catalogs/index.json");
            if (!index || !Array.isArray(index.files)) throw new Error("The catalog index needs a files array.");
        } catch (error) {
            bundledCatalogErrors.push("Cannot read shared monster catalog index.");
            console.warn("Statblock Forge catalog index:", error);
            return;
        }
        var files = index.files;
        if (files.some(function (file) {
            return typeof file !== "string" || !/^[a-z0-9][a-z0-9._-]*\.json$/i.test(file) || file.toLowerCase() === "index.json";
        }) || new Set(files.map(function (file) { return file.toLowerCase(); })).size !== files.length) {
            bundledCatalogErrors.push("Shared monster catalog index has invalid or duplicate filenames.");
            return;
        }
        var results = await Promise.allSettled(files.map(function (file) {
            return $.getJSON("js/JSON/monster-catalogs/" + encodeURIComponent(file)).then(validateCatalog);
        }));
        var combined = Object.create(null);
        results.forEach(function (result, index) {
            if (result.status === "rejected") {
                bundledCatalogErrors.push("Could not load " + files[index] + ".");
                console.warn("Statblock Forge catalog " + files[index] + ":", result.reason);
                return;
            }
            Object.keys(result.value).forEach(function (slug) {
                if (combined[slug]) bundledCatalogErrors.push("Duplicate monster key " + slug + " in " + files[index] + ".");
                else combined[slug] = Object.assign({}, result.value[slug], {
                    listLabel: result.value[slug].name + " (" + catalogDisplayName(files[index]) + ")"
                });
            });
        });
        bundledMonsterCatalog = combined;
    }

    function openCatalogDb() {
        return new Promise(function (resolve, reject) {
            var request = indexedDB.open("statblock-forge-catalogs", 1);
            request.onupgradeneeded = function () { request.result.createObjectStore("catalogs"); };
            request.onsuccess = function () { resolve(request.result); };
            request.onerror = function () { reject(request.error || new Error("Could not open catalog storage.")); };
        });
    }

    function readImportedCatalog() {
        if (importedCatalogLoad) return importedCatalogLoad;
        importedCatalogLoad = openCatalogDb().then(function (db) {
            return new Promise(function (resolve, reject) {
                var request = db.transaction("catalogs", "readonly").objectStore("catalogs").get("5etools");
                request.onsuccess = function () { resolve(request.result || {}); };
                request.onerror = function () { reject(request.error); };
            }).finally(function () { db.close(); });
        }).then(function (stored) {
            importedMonsterCatalog = stored;
            return stored;
        }).catch(function (error) {
            console.warn("Could not read imported monster catalog:", error);
            return {};
        });
        return importedCatalogLoad;
    }

    function saveImportedCatalog(monsters) {
        return openCatalogDb().then(function (db) {
            return new Promise(function (resolve, reject) {
                var tx = db.transaction("catalogs", "readwrite");
                tx.objectStore("catalogs").put(monsters, "5etools");
                tx.oncomplete = resolve;
                tx.onerror = function () { reject(tx.error || new Error("Could not save catalog.")); };
                tx.onabort = function () { reject(tx.error || new Error("Catalog save was aborted.")); };
            }).finally(function () { db.close(); });
        });
    }

    async function importCatalogFile(file) {
        if (!file) return;
        try {
            var catalog = JSON.parse(await file.text());
            var validated = validateCatalog(catalog);
            var count = Object.keys(validated).length;
            if (typeof file.name === "string" && file.name.trim()) {
                Object.keys(validated).forEach(function (slug) {
                    validated[slug] = Object.assign({}, validated[slug], {
                        listLabel: validated[slug].name + " (" + catalogDisplayName(file.name) + ")"
                    });
                });
            }
            await saveImportedCatalog(validated);
            importedMonsterCatalog = validated;
            importedCatalogLoad = Promise.resolve(validated);
            refreshList();
            window.alert("Imported " + count + " monsters. Search the Preset list to load one.");
        } catch (error) {
            window.alert("Catalog import failed: " + (error.message || String(error)));
        }
    }

    function getCustomList() {
        var m = getCustomMonsters();
        return Object.keys(m).map(function (slug) {
            var mon = m[slug];
            var cr = mon.cr != null && mon.cr !== "" ? mon.cr : null;
            var baseName = (mon.listLabel != null && String(mon.listLabel).trim() !== "")
                ? String(mon.listLabel).trim()
                : (mon.name || slug) + " (custom)";
            return { source: "custom", slug: slug, name: baseName, challenge_rating: cr };
        });
    }

    // Minimal offline fallback: most commonly used SRD monsters when API and cache are unavailable.
    var MONSTER_LIST_FALLBACK = [
        { slug: "goblin", name: "Goblin" }, { slug: "orc", name: "Orc" }, { slug: "owlbear", name: "Owlbear" },
        { slug: "adult-red-dragon", name: "Adult Red Dragon" }, { slug: "young-red-dragon", name: "Young Red Dragon" },
        { slug: "beholder", name: "Beholder" }, { slug: "mind-flayer", name: "Mind Flayer" },
        { slug: "vampire", name: "Vampire" }, { slug: "werewolf", name: "Werewolf" },
        { slug: "skeleton", name: "Skeleton" }, { slug: "zombie", name: "Zombie" }, { slug: "ghost", name: "Ghost" },
        { slug: "wraith", name: "Wraith" }, { slug: "troll", name: "Troll" }, { slug: "ogre", name: "Ogre" },
        { slug: "hill-giant", name: "Hill Giant" }, { slug: "fire-giant", name: "Fire Giant" },
        { slug: "hydra", name: "Hydra" }, { slug: "chimera", name: "Chimera" }, { slug: "manticore", name: "Manticore" },
        { slug: "basilisk", name: "Basilisk" }, { slug: "gelatinous-cube", name: "Gelatinous Cube" },
        { slug: "rust-monster", name: "Rust Monster" }, { slug: "displacer-beast", name: "Displacer Beast" },
        { slug: "phase-spider", name: "Phase Spider" }, { slug: "bulette", name: "Bulette" }, { slug: "stirge", name: "Stirge" },
        { slug: "kobold", name: "Kobold" }, { slug: "gnoll", name: "Gnoll" }, { slug: "hobgoblin", name: "Hobgoblin" },
        { slug: "bugbear", name: "Bugbear" }, { slug: "lizardfolk", name: "Lizardfolk" },
        { slug: "bandit", name: "Bandit" }, { slug: "guard", name: "Guard" }, { slug: "knight", name: "Knight" },
        { slug: "assassin", name: "Assassin" }, { slug: "acolyte", name: "Acolyte" }, { slug: "cultist", name: "Cultist" },
        { slug: "druid", name: "Druid" }, { slug: "mage", name: "Mage" }, { slug: "priest", name: "Priest" },
        { slug: "veteran", name: "Veteran" }, { slug: "bandit-captain", name: "Bandit Captain" },
        { slug: "berserker", name: "Berserker" }, { slug: "scout", name: "Scout" }, { slug: "spy", name: "Spy" },
        { slug: "thug", name: "Thug" }, { slug: "tribal-warrior", name: "Tribal Warrior" },
        { slug: "wolf", name: "Wolf" }, { slug: "brown-bear", name: "Brown Bear" }, { slug: "black-bear", name: "Black Bear" },
        { slug: "boar", name: "Boar" }, { slug: "rat", name: "Rat" }, { slug: "giant-spider", name: "Giant Spider" },
        { slug: "spider", name: "Spider" }, { slug: "eagle", name: "Eagle" }, { slug: "hawk", name: "Hawk" },
        { slug: "adult-black-dragon", name: "Adult Black Dragon" }, { slug: "adult-blue-dragon", name: "Adult Blue Dragon" },
        { slug: "adult-green-dragon", name: "Adult Green Dragon" }, { slug: "adult-white-dragon", name: "Adult White Dragon" },
        { slug: "young-black-dragon", name: "Young Black Dragon" }, { slug: "young-green-dragon", name: "Young Green Dragon" },
        { slug: "black-dragon-wyrmling", name: "Black Dragon Wyrmling" }, { slug: "red-dragon-wyrmling", name: "Red Dragon Wyrmling" },
        { slug: "dragon-turtle", name: "Dragon Turtle" }, { slug: "pseudodragon", name: "Pseudodragon" },
        { slug: "imp", name: "Imp" }, { slug: "quasit", name: "Quasit" }, { slug: "succubus-incubus", name: "Succubus/Incubus" },
        { slug: "nightmare", name: "Nightmare" }, { slug: "hell-hound", name: "Hell Hound" },
        { slug: "goblin-boss", name: "Goblin Boss" }, { slug: "orc-war-chief", name: "Orc War Chief" },
        { slug: "hobgoblin-captain", name: "Hobgoblin Captain" }, { slug: "gnoll-pack-lord", name: "Gnoll Pack Lord" },
        { slug: "skeleton-warhorse", name: "Skeleton Warhorse" }, { slug: "zombie-ogre", name: "Zombie Ogre" },
        { slug: "ghoul", name: "Ghoul" }, { slug: "specter", name: "Specter" }, { slug: "shadow", name: "Shadow" },
        { slug: "wight", name: "Wight" }, { slug: "mummy", name: "Mummy" }, { slug: "banshee", name: "Banshee" },
        { slug: "grick", name: "Grick" }, { slug: "carrion-crawler", name: "Carrion Crawler" },
        { slug: "umber-hulk", name: "Umber Hulk" }, { slug: "purple-worm", name: "Purple Worm" },
        { slug: "remorhaz", name: "Remorhaz" }, { slug: "frost-giant", name: "Frost Giant" },
        { slug: "stone-giant", name: "Stone Giant" }, { slug: "storm-giant", name: "Storm Giant" },
        { slug: "ettin", name: "Ettin" }, { slug: "cyclops", name: "Cyclops" },
        { slug: "harpy", name: "Harpy" }, { slug: "medusa", name: "Medusa" }, { slug: "gorgon", name: "Gorgon" },
        { slug: "griffon", name: "Griffon" }, { slug: "hippogriff", name: "Hippogriff" }, { slug: "pegasus", name: "Pegasus" },
        { slug: "unicorn", name: "Unicorn" }, { slug: "centaur", name: "Centaur" }, { slug: "satyr", name: "Satyr" },
        { slug: "dryad", name: "Dryad" }, { slug: "treant", name: "Treant" }, { slug: "shambling-mound", name: "Shambling Mound" },
        { slug: "ankheg", name: "Ankheg" }, { slug: "hook-horror", name: "Hook Horror" },
        { slug: "minotaur", name: "Minotaur" }, { slug: "minotaur-skeleton", name: "Minotaur Skeleton" },
        { slug: "gargoyle", name: "Gargoyle" }, { slug: "golem-clay", name: "Clay Golem" }, { slug: "golem-flesh", name: "Flesh Golem" },
        { slug: "golem-stone", name: "Stone Golem" }, { slug: "golem-iron", name: "Iron Golem" },
        { slug: "mage", name: "Mage" }, { slug: "archmage", name: "Archmage" }, { slug: "lich", name: "Lich" },
        { slug: "warlock", name: "Warlock" }, { slug: "cult-fanatic", name: "Cult Fanatic" },
        { slug: "druid", name: "Druid" }, { slug: "priest", name: "Priest" }, { slug: "cultist", name: "Cultist" },
        { slug: "commoner", name: "Commoner" }, { slug: "noble", name: "Noble" }, { slug: "bandit", name: "Bandit" },
        { slug: "scout", name: "Scout" }, { slug: "thug", name: "Thug" }, { slug: "tribal-warrior", name: "Tribal Warrior" },
        { slug: "wolf", name: "Wolf" }, { slug: "dire-wolf", name: "Dire Wolf" }, { slug: "giant-wolf-spider", name: "Giant Wolf Spider" },
        { slug: "giant-rat", name: "Giant Rat" }, { slug: "giant-bat", name: "Giant Bat" }, { slug: "giant-frog", name: "Giant Frog" },
        { slug: "giant-snake-constrictor", name: "Constrictor Snake" }, { slug: "giant-snake-venomous", name: "Poisonous Snake" },
        { slug: "crocodile", name: "Crocodile" }, { slug: "reef-shark", name: "Reef Shark" }, { slug: "warhorse", name: "Warhorse" },
        { slug: "elephant", name: "Elephant" }, { slug: "lion", name: "Lion" }, { slug: "tiger", name: "Tiger" },
        { slug: "brown-bear", name: "Brown Bear" }, { slug: "polar-bear", name: "Polar Bear" }, { slug: "ape", name: "Ape" },
        { slug: "black-pudding", name: "Black Pudding" }, { slug: "gelatinous-cube", name: "Gelatinous Cube" },
        { slug: "gray-ooze", name: "Gray Ooze" }, { slug: "ochre-jelly", name: "Ochre Jelly" },
        { slug: "goblin", name: "Goblin" }, { slug: "kobold", name: "Kobold" }, { slug: "orc", name: "Orc" },
        { slug: "skeleton", name: "Skeleton" }, { slug: "zombie", name: "Zombie" }, { slug: "ghoul", name: "Ghoul" },
        { slug: "shadow", name: "Shadow" }, { slug: "wraith", name: "Wraith" }, { slug: "ghost", name: "Ghost" },
        { slug: "specter", name: "Specter" }, { slug: "will-o-wisp", name: "Will-o'-Wisp" },
        { slug: "flameskull", name: "Flameskull" }, { slug: "gibbering-mouther", name: "Gibbering Mouther" },
        { slug: "grick-alpha", name: "Grick Alpha" }, { slug: "nothic", name: "Nothic" },
        { slug: "doppleganger", name: "Doppelganger" }, { slug: "invisible-stalker", name: "Invisible Stalker" },
        { slug: "phase-spider", name: "Phase Spider" }, { slug: "drider", name: "Drider" },
        { slug: "ettin", name: "Ettin" }, { slug: "troll", name: "Troll" }, { slug: "ogre", name: "Ogre" },
        { slug: "half-ogre", name: "Half-Ogre" }, { slug: "oni", name: "Oni" }
    ];

    // Fetch one Open5e page. Response has { results, next }. Follow "next" when a source exceeds limit=1000.
    function fetchOpen5ePage(url) {
        return fetch(url).then(function (res) { return res.ok ? res.json() : Promise.reject(new Error(res.statusText)); });
    }

    // Follow Open5e "next" pagination until no more pages; returns merged results array.
    async function fetchAllOpen5ePages(url) {
        var acc = [];
        var nextUrl = url;
        while (nextUrl) {
            var body = await fetchOpen5ePage(nextUrl);
            if (body.results && body.results.length) acc = acc.concat(body.results);
            nextUrl = body.next || null;
        }
        return acc;
    }

    function getCachedList() {
        try {
            var raw = localStorage.getItem(listCacheKey());
            if (!raw) return null;
            var parsed = JSON.parse(raw);
            if (!parsed || !Array.isArray(parsed.list)) return null;
            return { fetchedAt: parsed.fetchedAt || 0, list: parsed.list };
        } catch (e) {
            return null;
        }
    }

    function setCachedList(list, fetchedAt) {
        try {
            fetchedAt = fetchedAt || Date.now();
            localStorage.setItem(listCacheKey(), JSON.stringify({ fetchedAt: fetchedAt, list: list }));
        } catch (e) { /* ignore */ }
    }

    function isCacheStale(fetchedAt) {
        return !fetchedAt || (Date.now() - fetchedAt > CACHE_TTL_MS);
    }

    // Load custom catalog once, then merge Open5e + custom list with section headers.
    async function fetchMonsterList() {
        await readImportedCatalog();
        if (!customMonsterCatalogLoaded) {
            try {
                var customJson = await $.getJSON("js/JSON/custom-monsters.json");
                customMonsterCatalog = customJson && typeof customJson === "object" ? customJson : {};
                customMonsterCatalogLoaded = true;
            } catch (e) {
                customMonsterCatalog = {};
                customMonsterCatalogLoaded = true;
            }
            await loadBundledCatalogs();
        }
        var edition = getEdition();
        var pair = await Promise.allSettled([fetchAllOpen5ePages(srdListUrl(edition)), fetchAllOpen5ePages(TOB_URL)]);
        var srdResults = pair[0].status === "fulfilled" ? pair[0].value : [];
        var tobResults = pair[1].status === "fulfilled" ? pair[1].value : [];
        var list = [];
        list.push({ slug: "", name: srdSectionLabel(edition), source: "srd" });
        srdResults.forEach(function (m) {
            list.push({
                slug: m.key || m.slug,
                name: m.name,
                source: "srd",
                challenge_rating: m.challenge_rating
            });
        });
        list.push({ slug: "", name: "-Tome of Beasts (Kobold Press)-", source: "tob" });
        tobResults.forEach(function (m) {
            list.push({ slug: m.slug, name: m.name, source: "tob", challenge_rating: m.challenge_rating });
        });
        var customList = getCustomList();
        if (customList.length > 0) {
            list.push({ slug: "", name: "-Custom-", source: "custom" });
            customList.forEach(function (item) { list.push(item); });
        }
        return list;
    }

    var nameToSlugMap = {};
    var monsterSelectInstance = null;

    function formatMonsterOptionText(item) {
        var cr = item.challenge_rating != null && item.challenge_rating !== "" ? item.challenge_rating : null;
        return item.name + (cr != null ? " (CR " + cr + ")" : "");
    }

    function populateDatalistFromList(list) {
        var selectEl = document.getElementById("monster-select-input");
        if (!selectEl) return;
        nameToSlugMap = {};
        slugToSourceMap = {};
        var options = [];
        list.forEach(function (item) {
            if (!item.slug) return;
            slugToSourceMap[item.slug] = item.source || "open5e";
            nameToSlugMap[item.name] = item.slug;
            options.push({ value: item.slug, text: formatMonsterOptionText(item) });
        });
        if (typeof TomSelect !== "undefined") {
            if (monsterSelectInstance) {
                monsterSelectInstance.clearOptions();
                monsterSelectInstance.addOptions(options);
            } else {
                monsterSelectInstance = new TomSelect("#monster-select-input", {
                    options: options,
                    valueField: "value",
                    labelField: "text",
                    searchField: ["text"],
                    maxOptions: null,
                    maxItems: 1,
                    create: false,
                    allowEmptyOption: true,
                    placeholder: "Search monster…",
                    plugins: { clear_button: { title: "Clear" } },
                    onChange: function (val) {
                        var slugEl = document.getElementById("monster-select-slug");
                        if (slugEl) slugEl.value = val || "";
                        if (val) InputFunctions.GetPreset();
                    },
                    onType: function (value) {
                        if (this.items.length > 0 && value) {
                            this.clear();
                            this.setTextboxValue(value);
                            var slugEl = document.getElementById("monster-select-slug");
                            if (slugEl) slugEl.value = "";
                            this.refreshOptions(true);
                        }
                    }
                });
            }
        }
    }

    function setLoading(loading) {
        var loadingEl = document.getElementById("monster-select-loading");
        var useBtn = document.getElementById("monster-select-button");
        var refreshBtn = document.getElementById("monster-refresh-button");
        var defaultBtn = document.getElementById("monster-restore-default");
        var addToListBtn = document.getElementById("monster-add-to-list");
        if (monsterSelectInstance) monsterSelectInstance[loading ? "disable" : "enable"]();
        [useBtn, refreshBtn, defaultBtn, addToListBtn].forEach(function (el) {
            if (el) el.disabled = loading;
        });
        if (loadingEl) loadingEl.style.display = loading ? "inline" : "none";
        if (!loading) clearError();
    }

    function setError(message) {
        var errEl = document.getElementById("monster-select-error");
        if (errEl) {
            errEl.textContent = message || "";
            errEl.classList.toggle("monster-error-hidden", !message);
        }
    }

    function clearError() {
        setError("");
    }

    function loadMonsterList(forceRefresh) {
        setLoading(true);
        clearError();
        var cached = getCachedList();
        var useCacheFirst = !forceRefresh && cached && cached.list.length && !isCacheStale(cached.fetchedAt);
        if (useCacheFirst) {
            populateDatalistFromList(cached.list);
            setLoading(false);
        }
        function onFetched(list) {
            populateDatalistFromList(list);
            setCachedList(list);
            setLoading(false);
            if (bundledCatalogErrors.length) setError(bundledCatalogErrors.join(" "));
        }
        function onError() {
            if (cached && cached.list.length) {
                populateDatalistFromList(cached.list);
                setLoading(false);
                setError("Using cached list.");
            } else {
                populateDatalistFromList(MONSTER_LIST_FALLBACK);
                setLoading(false);
                setError("Offline: showing limited list.");
            }
        }
        return fetchMonsterList().then(onFetched).catch(onError);
    }

    function bindMonsterInput() {
        // Slug is synced via Tom Select onChange in populateDatalistFromList
        syncEditionToggleUi();
        var btn5e = document.getElementById("edition-5e-btn");
        var btn55e = document.getElementById("edition-55e-btn");
        if (btn5e) {
            btn5e.addEventListener("click", function () { onEditionChange("2014"); });
        }
        if (btn55e) {
            btn55e.addEventListener("click", function () { onEditionChange("2024"); });
        }
    }

    function refreshList() {
        try { localStorage.removeItem(listCacheKey()); } catch (e) { /* ignore */ }
        loadMonsterList(true);
    }

    function getPresetSource(slug) {
        return slugToSourceMap[slug] || "";
    }

    function findPresetByName(name) {
        var trimmed = String(name || "").trim();
        if (!trimmed) return null;
        var lower = trimmed.toLowerCase();
        var slug = nameToSlugMap[trimmed];
        if (!slug) {
            for (var n in nameToSlugMap) {
                if (Object.prototype.hasOwnProperty.call(nameToSlugMap, n) && n.toLowerCase() === lower) {
                    slug = nameToSlugMap[n];
                    break;
                }
            }
        }
        if (!slug) {
            var slugified = slugFromName(trimmed);
            if (slugToSourceMap[slugified]) slug = slugified;
            else {
                for (var s in slugToSourceMap) {
                    if (!Object.prototype.hasOwnProperty.call(slugToSourceMap, s)) continue;
                    if (s === slugified || s.slice(-(slugified.length + 1)) === "-" + slugified) {
                        slug = s;
                        break;
                    }
                }
            }
        }
        if (!slug) return null;
        return { slug: slug, source: slugToSourceMap[slug] || "srd" };
    }

    function getCustomPreset(slug) {
        var m = getCustomMonsters();
        return m[slug] || null;
    }

    function slugFromName(name) {
        // Name-derived key: rename orphans the old slug; distinct names can collide after slugify
        return (name || "").toLowerCase().trim().replace(/\s+/g, "-").replace(/[^a-z0-9-]/g, "") || "custom";
    }

    function addCustomPreset(monObj) {
        var slug = slugFromName(monObj.name);
        if (!slug) return false;
        var storage = getCustomFromStorage();
        storage[slug] = monObj;
        try {
            localStorage.setItem(CUSTOM_STORAGE_KEY, JSON.stringify(storage));
            refreshList();
            return slug;
        } catch (e) {
            return false;
        }
    }

    function getSelectInstance() {
        return monsterSelectInstance;
    }

    function setSelection(slug, displayText) {
        var slugEl = document.getElementById("monster-select-slug");
        if (slugEl) slugEl.value = slug || "";
        if (monsterSelectInstance) {
            if (slug && displayText) {
                var opt = monsterSelectInstance.options[slug];
                if (!opt) monsterSelectInstance.addOption({ value: slug, text: displayText });
            }
            monsterSelectInstance.setValue(slug || "");
        }
    }

    function removeCustomPreset(slug) {
        var storage = getCustomFromStorage();
        if (!(slug in storage)) return false;
        delete storage[slug];
        try {
            localStorage.setItem(CUSTOM_STORAGE_KEY, JSON.stringify(storage));
            refreshList();
            return true;
        } catch (e) {
            return false;
        }
    }

    function updateCustomPreset(slug, updates) {
        var storage = getCustomFromStorage();
        if (!(slug in storage)) return false;
        var mon = storage[slug];
        if (updates.listLabel !== undefined) mon.listLabel = updates.listLabel;
        storage[slug] = mon;
        try {
            localStorage.setItem(CUSTOM_STORAGE_KEY, JSON.stringify(storage));
            refreshList();
            return true;
        } catch (e) {
            return false;
        }
    }

    function openManagePresets() {
        var storage = getCustomFromStorage();
        var slugs = Object.keys(storage);
        var listEl = document.getElementById("manage-presets-list");
        var emptyEl = document.getElementById("manage-presets-empty");
        if (!listEl || !emptyEl) return;
        listEl.innerHTML = "";
        emptyEl.style.display = slugs.length === 0 ? "block" : "none";
        slugs.forEach(function (slug) {
            var mon = storage[slug];
            var displayName = (mon.listLabel != null && String(mon.listLabel).trim() !== "")
                ? String(mon.listLabel).trim()
                : (mon.name || slug) + " (custom)";
            var row = document.createElement("div");
            row.className = "mb-3 manage-preset-row";
            row.setAttribute("data-slug", slug);
            var label = document.createElement("label");
            label.className = "form-label small text-muted mb-1";
            label.textContent = slug;
            var div = document.createElement("div");
            div.className = "input-group input-group-sm";
            var input = document.createElement("input");
            input.type = "text";
            input.className = "form-control manage-preset-display-name";
            input.placeholder = "Display name (empty = name + \"(custom)\")";
            input.value = displayName;
            input.setAttribute("aria-label", "Display name for " + slug);
            var delBtn = document.createElement("button");
            delBtn.type = "button";
            delBtn.className = "btn btn-outline-danger";
            delBtn.textContent = "Delete";
            delBtn.setAttribute("aria-label", "Remove preset " + slug);
            delBtn.onclick = function () {
                if (removeCustomPreset(slug)) row.remove();
                if (document.querySelectorAll("#manage-presets-list .manage-preset-row").length === 0)
                    document.getElementById("manage-presets-empty").style.display = "block";
            };
            input.onchange = function () {
                updateCustomPreset(slug, { listLabel: input.value.trim() });
            };
            input.onblur = function () {
                updateCustomPreset(slug, { listLabel: input.value.trim() });
            };
            div.appendChild(input);
            div.appendChild(delBtn);
            row.appendChild(label);
            row.appendChild(div);
            listEl.appendChild(row);
        });
        var modalEl = document.getElementById("manage-presets-modal");
        if (modalEl) {
            if (typeof bootstrap !== "undefined" && bootstrap.Modal && typeof bootstrap.Modal.getOrCreateInstance === "function") {
                var modal = bootstrap.Modal.getOrCreateInstance(modalEl);
                modal.show();
            } else if (typeof $ !== "undefined") {
                $(modalEl).modal("show");
            }
        }
    }

    return {
        loadMonsterList: loadMonsterList,
        refreshList: refreshList,
        bindMonsterInput: bindMonsterInput,
        getPresetSource: getPresetSource,
        findPresetByName: findPresetByName,
        getCustomPreset: getCustomPreset,
        getCustomMonsters: getCustomMonsters,
        getCustomFromStorage: getCustomFromStorage,
        importCatalogFile: importCatalogFile,
        slugFromName: slugFromName,
        addCustomPreset: addCustomPreset,
        removeCustomPreset: removeCustomPreset,
        updateCustomPreset: updateCustomPreset,
        openManagePresets: openManagePresets,
        getSelectInstance: getSelectInstance,
        setSelection: setSelection,
        getEdition: getEdition,
        setEdition: setEdition,
        onEditionChange: onEditionChange,
        CUSTOM_STORAGE_KEY: CUSTOM_STORAGE_KEY
    };
})();

// Document ready function
$(function () {
    MonsterPresets.bindMonsterInput();
    MonsterPresets.loadMonsterList();

    // Load the json data
    $.getJSON("js/JSON/statblockdata.json", function (json) {
        data = json;

        // Set the default monster in case there isn't one saved
        GetVariablesFunctions.SetPreset(data.defaultPreset);

        // Load saved data
        SavedData.RetrieveFromLocalStorage();

        Populate();

        // A monster handed over in the link (for example from TableForge) replaces the saved one.
        // Drop it from the address so a reload keeps later edits instead of reopening the original.
        try {
            var handedOver = StatblockHandoff.monsterText(window.location.hash);
            if (handedOver !== null) {
                history.replaceState(null, "", window.location.pathname + window.location.search);
                SavedData.LoadFromText(handedOver);
            }
        } catch (e) {
            window.alert("Could not open the linked monster: " + (e.message || e));
        }
    });

    FormFunctions.ShowHideFormatHelper();
});

function Populate() {
    // null/undefined → auto; a concrete number (including 0) → treat as a persisted manual break
    separationPointManual = mon.separationPoint != null;
    FormFunctions.SetLegendaryDescriptionForm();
    FormFunctions.SetMythicDescriptionForm();
    FormFunctions.SetLairDescriptionForm();
    FormFunctions.SetLairDescriptionEndForm();
    FormFunctions.SetRegionalDescriptionForm();
    FormFunctions.SetRegionalDescriptionEndForm();
    FormFunctions.SetCommonAbilitiesDropdown();

    // Populate the stat block
    FormFunctions.InitForms();
    FormFunctions.SetForms();
    UpdateStatblock();
    updateAddButtonVisibility();
}
