-- Every route WirePlumber sets on a sound card starts at 0 and muted, instead
-- of at the volume its state or configuration gives.
SimpleEventHook {
  name = "aurora-kit/start-muted",
  after = { "device/find-stored-routes", "device/find-best-routes", "device/apply-route-props" },
  before = "device/apply-routes",
  interests = {
    EventInterest {
      Constraint { "event.type", "=", "select-routes" },
    },
  },
  execute = function (event)
    local muted = {}
    for device_id, route in pairs (event:get_data ("selected-routes") or {}) do
      muted [device_id] = Json.Object {
        index = Json.Raw (route):parse ().index,
        props = Json.Object { mute = true, channelVolumes = Json.Array { 0.0 } },
      }:to_string ()
    end
    event:set_data ("selected-routes", muted)
  end
}:register ()
