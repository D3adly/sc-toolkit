"""5.0 guilds: a career-board contract needs the contractor's rank AND a rank in its guild, and
pays rep to both. Record shapes copied from PTU 5.0.202 (build 13284307)."""

import unittest

from app import contracts

S = "SReputationStandingParams."


class FakeDC:
    def __init__(self, records: dict):
        self.records = records

    def record(self, name, max_depth=64):
        return self.records.get(name)

    def record_names(self, prefix):
        return [n for n in self.records if n.startswith(prefix)]


def _standing(name, rep, loc):
    return {"_type": "SReputationStandingParams", "name": name, "displayName": f"@{loc}", "minReputation": rep}


RECORDS = {
    "FactionReputation.FactionReputation_Lawful_ShubinInterstellar": {"displayName": "@Shubin_RepUI_Name"},
    "FactionReputation.FactionReputation_Guild_Industrial": {"displayName": "@URW_RepUI_Name"},
    "SReputationScopeParams.FactionReputationScope": {
        "scopeName": "FactionReputation", "displayName": "@Standing",
        "standingMap": {"standings": [f"@{S}ReputationStanding_FactionRep_Rank{i}" for i in range(7)]}},
    "SReputationScopeParams.ReputationScope_Guild": {
        "scopeName": "Guild", "displayName": "@Standing",
        "standingMap": {"standings": [f"@{S}ReputationStanding_Guild_{i:02d}" for i in (0, 1, 2, 3, 50)]}},
    "SReputationRewardAmount.GuildRepReward_Hard": {"reputationAmount": 200},
    "SReputationRewardAmount.FactionRepReward_Hard": {"reputationAmount": 200},
}
for i, (rep, loc) in enumerate([(0, "Applicant"), (800, "Jr"), (2200, "Contractor"), (5800, "Sr"),
                                (15000, "Vet"), (38000, "Head"), (95250, "Elite")]):
    RECORDS[f"{S}ReputationStanding_FactionRep_Rank{i}"] = _standing(f"Rank{i}", rep, loc)
for i, rep, loc in [(0, 0, "Applicant"), (1, 513, "Jr"), (2, 2051, "Contractor"), (3, 4615, "Sr"),
                    (50, 1282000, "Placeholder")]:
    RECORDS[f"{S}ReputationStanding_Guild_{i:02d}"] = _standing(f"Guild_{i:02d}", rep, loc)

LOC = {"shubin_repui_name": "Shubin Interstellar", "urw_repui_name": "United Resource Workers",
       "standing": "Standing", "applicant": "Applicant", "jr": "Jr. Contractor", "contractor": "Contractor",
       "sr": "Sr. Contractor", "vet": "Veteran Contractor", "head": "Head Contractor",
       "elite": "Elite Contractor", "placeholder": "<= PLACEHOLDER =>"}

HANDLER = {"factionReputation": "@FactionReputation.FactionReputation_Lawful_ShubinInterstellar",
           "reputationScope": "@SReputationScopeParams.FactionReputationScope"}


def _rep_result(faction, scope, reward):
    return {"_type": "ContractResult_LegacyReputation", "contractResultReputationAmounts": {
        "_type": "SReputationAmountParams", "factionReputation": f"@FactionReputation.{faction}",
        "reputationScope": f"@SReputationScopeParams.{scope}", "reward": f"@SReputationRewardAmount.{reward}"}}


CAREER = {
    "_type": "CareerContract", "debugName": "CB_URW_Shubin_Test",
    "minStanding": f"@{S}ReputationStanding_FactionRep_Rank2",
    "maxStanding": f"@{S}ReputationStanding_FactionRep_Rank6",
    "additionalPrerequisites": [{
        "_type": "ContractPrerequisite_Reputation", "exclude": False,
        "factionReputation": "@FactionReputation.FactionReputation_Guild_Industrial",
        "scope": "@SReputationScopeParams.ReputationScope_Guild",
        "minStanding": f"@{S}ReputationStanding_Guild_03", "maxStanding": f"@{S}ReputationStanding_Guild_50"}],
    "contractResults": {"_type": "ContractResults", "contractResults": [
        _rep_result("FactionReputation_Guild_Industrial", "ReputationScope_Guild", "GuildRepReward_Hard"),
        _rep_result("FactionReputation_Lawful_ShubinInterstellar", "FactionReputationScope",
                    "FactionRepReward_Hard")]},
}


class GuildRequirements(unittest.TestCase):
    def setUp(self):
        self.ex = contracts._Extractor(FakeDC(RECORDS), LOC)

    def test_both_ranks_listed(self):
        info = self.ex.contract(CAREER, "Shubin_CareerBoard", {}, HANDLER)
        own, guild = info["requirements"]
        self.assertEqual((own["who"], own["guild"], own["rank"], own["index"]),
                         ("Shubin Interstellar", False, "Contractor", 2))
        self.assertEqual(own["max_rank"], "Elite Contractor")
        self.assertEqual((guild["who"], guild["guild"], guild["rank"], guild["index"]),
                         ("United Resource Workers", True, "Sr. Contractor", 3))
        self.assertEqual(guild["max_rank"], "", "the guild ladder's placeholder top isn't shown")
        self.assertEqual(info["guild"], "United Resource Workers")

    def test_rank_stays_the_contractors(self):
        info = self.ex.contract(CAREER, "Shubin_CareerBoard", {}, HANDLER)
        self.assertEqual(info["rank"], "Contractor")
        self.assertEqual(info["rank_index"], 2)

    def test_rep_split_between_contractor_and_guild(self):
        info = self.ex.contract(CAREER, "Shubin_CareerBoard", {}, HANDLER)
        self.assertEqual(info["rep"], 200)
        self.assertEqual(info["guild_rep"], 200)
        self.assertEqual(info["contractor"], "Shubin Interstellar", "a guild is never the contractor")
        self.assertEqual({(r["who"], r["guild"]) for r in info["rep_rewards"]},
                         {("Shubin Interstellar", False), ("United Resource Workers", True)})

    def test_no_guild_before_5_0(self):
        plain = {k: v for k, v in CAREER.items() if k != "additionalPrerequisites"}
        plain["contractResults"] = {"contractResults": [CAREER["contractResults"]["contractResults"][1]]}
        info = self.ex.contract(plain, "Shubin", {}, HANDLER)
        self.assertEqual(info["guild"], "")
        self.assertIsNone(info["guild_rep"])
        self.assertEqual([r["guild"] for r in info["requirements"]], [False])


    def test_calculated_rep_flagged(self):
        calc = dict(CAREER, contractResults={"contractResults": [{
            "_type": "ContractResult_CalculatedReputation",
            "factionReputation": "@FactionReputation.FactionReputation_Lawful_ShubinInterstellar",
            "reputationScope": "@SReputationScopeParams.FactionReputationScope"}]})
        info = self.ex.contract(calc, "Shubin", {}, HANDLER)
        self.assertTrue(info["rep_calculated"])
        self.assertIsNone(info["rep"])


if __name__ == "__main__":
    unittest.main()
