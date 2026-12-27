package com.davidpovarsky.pureline

import android.app.admin.DevicePolicyManager as Policy
import org.junit.Assert.*
import org.junit.Test

class ManagementTest {
    @Test fun `only a whole phone offered by Android can be enrolled`() {
        val phone = Policy.PROVISIONING_MODE_FULLY_MANAGED_DEVICE
        val work = Policy.PROVISIONING_MODE_MANAGED_PROFILE
        for (api in 29..36) {
            assertEquals(api < 31, supportsPhone(api, null))
            assertTrue(supportsPhone(api, listOf(work, phone)))
            assertFalse(supportsPhone(api, listOf(work)))
            assertFalse(supportsPhone(api, emptyList()))
        }
    }

    @Test fun `restrict only paths around filtering`() {
        val rules = setOf("no_config_vpn", "no_safe_boot", "no_config_credentials", "no_add_user",
            "no_user_switch", "no_debugging_features", "no_factory_reset")
        assertEquals(rules + "no_add_managed_profile", phoneRules(29).toSet())
        for (api in 30..36) assertEquals(rules, phoneRules(api).toSet())
    }

    @Test fun `a failed policy still runs the other releases and requests a retry`() {
        var cleared = false
        assertFalse(applyPolicies(listOf({ error("system busy") }, { cleared = true })))
        assertTrue(cleared)
        assertTrue(applyPolicies(listOf({ cleared = false })))
    }
}
