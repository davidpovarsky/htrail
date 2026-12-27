package com.davidpovarsky.pureline

import androidx.annotation.StringRes

enum class Mark { On, Wait, Attention, Off, Plus }

/** The one sentence on screen. "On" only when pictures are really checked. Order as in docs/PLATFORM_APPS.md. */
enum class Sentence(@StringRes val title: Int, @StringRes val detail: Int, val mark: Mark) {
    Unreadable(R.string.status_unreadable_title, R.string.status_unreadable_detail, Mark.Attention),
    Removed(R.string.status_removed_title, R.string.status_removed_detail, Mark.Attention),
    Unfiltered(R.string.status_unfiltered_title, R.string.status_unfiltered_detail, Mark.Off),
    Blocked(R.string.status_blocked_title, R.string.status_blocked_detail, Mark.Off),
    Approval(R.string.status_approval_title, R.string.status_approval_detail, Mark.Attention),
    On(R.string.status_on_title, R.string.status_on_detail, Mark.On),
    Checking(R.string.status_checking_title, R.string.status_checking_detail, Mark.Wait),
    Unconfirmed(R.string.status_unconfirmed_title, R.string.status_unconfirmed_detail, Mark.Attention),
    Connecting(R.string.status_connecting_title, R.string.status_connecting_detail, Mark.Wait),
    Failed(R.string.status_failed_title, R.string.status_failed_detail, Mark.Attention),
    Off(R.string.status_off_title, R.string.status_off_detail, Mark.Off);

    companion object {
        fun of(state: State): Sentence {
            if (state.unreadable) return Unreadable
            if (state.removed) return Removed
            if (state.connected && state.level == "none") return Unfiltered
            if (state.connected && state.level == "blocked") return Blocked
            return when (state.phase) {
                Phase.On -> if (state.trusted) On else Approval
                Phase.Checking -> Checking
                Phase.Unconfirmed -> Unconfirmed
                Phase.Connecting -> Connecting
                Phase.Failed -> Failed
                Phase.Off -> Off
            }
        }

        @StringRes fun level(level: String) = when (level) {
            "high" -> R.string.level_high
            "none" -> R.string.level_none
            "blocked" -> R.string.level_blocked
            else -> R.string.level_unknown
        }
    }
}

val State.connected get() = phase == Phase.On || phase == Phase.Checking || phase == Phase.Unconfirmed

@get:StringRes val Problem.text get() = when (this) {
    Problem.NotOpen -> R.string.join_not_open
    Problem.BadCode -> R.string.join_bad_code
    Problem.Rejected -> R.string.join_rejected
    Problem.Unreachable -> R.string.join_unreachable
    Problem.Removed -> R.string.join_removed
    Problem.System -> R.string.error_system
    Problem.VpnRefused -> R.string.error_vpn
    Problem.LockShort -> R.string.lock_short
    Problem.LockHeld -> R.string.lock_held
    Problem.LockWrong -> R.string.lock_wrong
    Problem.LockWait -> R.string.lock_wait
    Problem.LockNotReady -> R.string.lock_not_ready
}
