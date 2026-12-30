#include <cstdio>

#include "Game/Player_generated.h"
#include "Game/player.pb.h"
#include "Game/v2/Player_generated.h"
#include "MOTD.h"
#include "Top_generated.h"
#include "all_bin.h"
#include "api/event.pb.h"
#include "assets_cmake.h"
#include "empty_txt.h"
#include "levels/Level_generated.h"
#include "stamp.h"
#if SERVICE
#include "Game/service.grpc.pb.h"
#endif

int main() {
  using namespace game::assets;
  unsigned sum = 0;
  for (std::size_t i = 0; i < all_bin_size; ++i) sum += all_bin_data[i];
  int from_flatbuffers = static_cast<int>(Color::Green);
  int from_protobuf = static_cast<int>(common::Green);
  static_assert(static_cast<int>(Base::High) == 1 && api::Some == 1, "Indirect schemas");
  static_assert(fetched::Last == 1, "A library in the build tree");
#if FLATC
  PlayerT table;
  table.color = Color::Green;
  from_flatbuffers = static_cast<int>(table.color);
#endif
#if PROTOC
  game::Player message;
  message.set_color(common::Green);
  from_protobuf = static_cast<int>(message.color());
#endif
  const char* service = "game.Greeter";
#if SERVICE
  service = game::Greeter::service_full_name();
#endif
  std::printf("%s %d %d %d %d; %d %u; %d; %.*s", service, from_flatbuffers, from_protobuf,
              static_cast<int>(v2::Class::Mage), static_cast<int>(Level_Two),
              static_cast<int>(all_bin_size), sum,
              static_cast<int>(empty_txt_size), static_cast<int>(MOTD_size),
              reinterpret_cast<const char*>(MOTD_data));
}
