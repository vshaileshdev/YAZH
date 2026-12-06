package com.yazh.child.ui

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material3.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.yazh.shared.ui.*

class LockOverlayActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val blockedPackage = intent.getStringExtra("blocked_package") ?: "This app"
        val forceLocked = intent.getBooleanExtra("force_locked", false)

        setContent {
            YazhSqueezeTheme {
                Surface(modifier = Modifier.fillMaxSize(), color = SqueezeTokens.Paper) {
                    Column(
                        modifier = Modifier.fillMaxSize().padding(24.dp),
                        verticalArrangement = Arrangement.Center,
                        horizontalAlignment = Alignment.CenterHorizontally,
                    ) {
                        SqueezeCreamCard {
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(10.dp),
                            ) {
                                Icon(
                                    imageVector = Icons.Rounded.Lock,
                                    contentDescription = null,
                                    tint = if (forceLocked) SqueezeTokens.Danger else SqueezeTokens.CardInk,
                                )
                                Text(
                                    text = if (forceLocked) "Device paused by parent" else "Complete a task first",
                                    style = MaterialTheme.typography.headlineSmall,
                                    color = SqueezeTokens.CardInk,
                                )
                            }
                            Text(
                                text = if (forceLocked) {
                                    "Your parent has paused access to apps right now."
                                } else {
                                    "$blockedPackage is gated right now. Finish a quick learning, reading, or chore task to earn minutes."
                                },
                                style = MaterialTheme.typography.bodyLarge,
                                color = SqueezeTokens.CardMuted,
                            )
                            Spacer(modifier = Modifier.height(6.dp))
                            if (!forceLocked) {
                                SqueezePrimaryButton(
                                    text = "Open Today's Tasks",
                                    modifier = Modifier.fillMaxWidth(),
                                    onClick = {
                                        startActivity(Intent(this@LockOverlayActivity, ChildMainActivity::class.java))
                                        finish()
                                    },
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}
