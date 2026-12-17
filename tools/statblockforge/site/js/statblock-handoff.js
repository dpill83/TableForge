// Another tool (such as TableForge) can open Statblock Forge with a monster in the URL fragment:
//   dnd-statblock#monster=<encodeURIComponent(JSON of a .monster file)>
// The fragment never reaches the server, so the monster is not uploaded anywhere.
var StatblockHandoff = {
    PREFIX: "#monster=",

    // Returns the monster JSON text, or null when the fragment carries no monster.
    monsterText: function (hash) {
        if (typeof hash !== "string" || hash.indexOf(StatblockHandoff.PREFIX) !== 0) return null;
        try {
            return decodeURIComponent(hash.slice(StatblockHandoff.PREFIX.length));
        } catch (e) {
            throw new Error("The monster link is damaged. Open it again from where you found it.");
        }
    }
};

if (typeof module !== "undefined" && module.exports) module.exports = StatblockHandoff;
