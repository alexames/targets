// Packs a monster into a buffer, checks the buffer as if it came from a file, and reads it.

#include <iostream>
#include <memory>

#include "game/monster_generated.h"

int main() {
  auto sword = std::make_unique<game::ItemT>();
  sword->name = "Sword";
  sword->rarity = game::Rarity::Rare;

  game::MonsterT orc;
  orc.name = "Orc";
  orc.loot.push_back(std::move(sword));

  flatbuffers::FlatBufferBuilder builder;
  builder.Finish(game::Monster::Pack(builder, &orc));

  flatbuffers::Verifier verifier(builder.GetBufferPointer(), builder.GetSize());
  if (!game::VerifyMonsterBuffer(verifier)) {
    std::cerr << "The buffer holds no monster\n";
    return 1;
  }

  const game::Monster* monster = game::GetMonster(builder.GetBufferPointer());
  const game::Item* item = monster->loot()->Get(0);
  std::cout << monster->name()->str() << " has " << monster->hit_points() << " hit points and a "
            << game::EnumNameRarity(item->rarity()) << " " << item->name()->str() << "\n";
  return 0;
}
