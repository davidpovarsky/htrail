// Pureline's one addition to WireGuard's firewall; build_native.ps1 puts it beside WireGuard's own rules.
// Without it, everything outside the tunnel is blocked, and with it the printer at home.

package firewall

import (
	"runtime"
	"unsafe"
)

// Addresses that exist only inside a home, and the two multicast ranges devices use to find each other.
// None of them leads to the internet. Name lookups to them stay blocked: that rule weighs more.
var homeNetwork = []wtFwpV4AddrAndMask{
	{0x0a000000, 0xff000000}, // 10.0.0.0/8
	{0xac100000, 0xfff00000}, // 172.16.0.0/12
	{0xc0a80000, 0xffff0000}, // 192.168.0.0/16
	{0xa9fe0000, 0xffff0000}, // 169.254.0.0/16
	{0xe0000000, 0xffffff00}, // 224.0.0.0/24
	{0xeffffffa, 0xffffffff}, // 239.255.255.250
}

func permitHomeNetwork(session uintptr, baseObjects *baseObjects, weight uint8) error {
	conditions := make([]wtFwpmFilterCondition0, len(homeNetwork))
	for i := range homeNetwork {
		// The same condition repeated means "any of these".
		conditions[i].fieldKey = cFWPM_CONDITION_IP_REMOTE_ADDRESS
		conditions[i].matchType = cFWP_MATCH_EQUAL
		conditions[i].conditionValue._type = cFWP_V4_ADDR_MASK
		conditions[i].conditionValue.value = uintptr(unsafe.Pointer(&homeNetwork[i]))
	}
	displayData, err := createWtFwpmDisplayData0("Permit the home network (IPv4)", "")
	if err != nil {
		return wrapErr(err)
	}
	filter := wtFwpmFilter0{
		displayData:         *displayData,
		providerKey:         &baseObjects.provider,
		subLayerKey:         baseObjects.filters,
		weight:              filterWeight(weight),
		numFilterConditions: uint32(len(conditions)),
		filterCondition:     (*wtFwpmFilterCondition0)(unsafe.Pointer(&conditions[0])),
		action:              wtFwpmAction0{_type: cFWP_ACTION_PERMIT},
	}
	filterID := uint64(0)
	filter.layerKey = cFWPM_LAYER_ALE_AUTH_CONNECT_V4
	if err = fwpmFilterAdd0(session, &filter, 0, &filterID); err != nil {
		return wrapErr(err)
	}
	filter.layerKey = cFWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V4
	if err = fwpmFilterAdd0(session, &filter, 0, &filterID); err != nil {
		return wrapErr(err)
	}
	runtime.KeepAlive(conditions)
	return nil
}
