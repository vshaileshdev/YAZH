package com.yazh.child.control

import android.app.admin.DeviceAdminReceiver
import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import com.yazh.child.data.ChildSessionStore

class ChildDeviceAdminReceiver : DeviceAdminReceiver() {

    override fun onDisableRequested(context: Context, intent: Intent): CharSequence {
        val store = ChildSessionStore(context)
        store.tamperPendingReport = true
        store.tamperReason = "Child requested to disable Device Admin"
        return "Disabling parental protection will notify your parent and lock restricted apps."
    }

    override fun onDisabled(context: Context, intent: Intent) {
        val store = ChildSessionStore(context)
        store.tamperPendingReport = true
        store.tamperReason = "Device Admin was disabled"
    }

    companion object {
        fun componentName(context: Context): ComponentName =
            ComponentName(context, ChildDeviceAdminReceiver::class.java)

        fun isDeviceOwner(context: Context): Boolean {
            val dpm = context.getSystemService(Context.DEVICE_POLICY_SERVICE) as DevicePolicyManager
            return dpm.isDeviceOwnerApp(context.packageName)
        }

        fun applyUninstallProtectionIfOwner(context: Context) {
            val dpm = context.getSystemService(Context.DEVICE_POLICY_SERVICE) as DevicePolicyManager
            if (dpm.isDeviceOwnerApp(context.packageName)) {
                dpm.setUninstallBlocked(componentName(context), context.packageName, true)
            }
        }
    }
}
