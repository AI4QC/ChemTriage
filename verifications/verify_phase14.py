
import asyncio
from chemconsensus.models.schemas import ActionDirective, ActionTag
from chemconsensus.iot.gateway import MockMQTTGateway, MockZigbeeGateway
from chemconsensus.iot.kill_switch import IoTKillSwitchHub

async def verify_phase14_routing():
    print("\n[Test] Phase 14: Multi-Protocol IoT Routing")
    
    # 1. Setup Hub with two gateways
    mqtt_gw = MockMQTTGateway()
    zigbee_gw = MockZigbeeGateway()
    
    hub = IoTKillSwitchHub()
    hub.register_gateway("mqtt", mqtt_gw)
    hub.register_gateway("zigbee", zigbee_gw)
    
    # 2. Test ABORT (should broadcast to ALL)
    print("\n--- Testing ABORT (Broadcast) ---")
    abort_d = ActionDirective(
        tag=ActionTag.ABORT,
        target="all",
        reasoning="Critical failure"
    )
    await hub.execute(abort_d)
    
    # 3. Test PURGE via Zigbee (e.g., specific gas valve)
    print("\n--- Testing PURGE via Zigbee ---")
    purge_d = ActionDirective(
        tag=ActionTag.PURGE,
        target="nitrogen_valve_1",
        protocol="zigbee",
        reasoning="Oxygen displacement needed"
    )
    await hub.execute(purge_d)
    
    # 4. Test COOL_DOWN via MQTT (e.g., high-power chiller)
    print("\n--- Testing COOL_DOWN via MQTT ---")
    cool_d = ActionDirective(
        tag=ActionTag.COOL_DOWN,
        target="chiller_unit",
        protocol="mqtt",
        reasoning="Exotherm mitigation"
    )
    await hub.execute(cool_d)
    
    # 5. Test Fallback (Unknown protocol fallbacks to MQTT)
    print("\n--- Testing Fallback (Unknown -> MQTT) ---")
    fallback_d = ActionDirective(
        tag=ActionTag.VENT,
        target="hood_fan",
        protocol="unknown_link",
        reasoning="Standard ventilation"
    )
    await hub.execute(fallback_d)

    print("\n✅ Phase 14 Verification Complete.")

if __name__ == "__main__":
    asyncio.run(verify_phase14_routing())
