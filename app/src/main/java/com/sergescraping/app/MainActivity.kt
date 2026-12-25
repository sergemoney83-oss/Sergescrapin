package com.sergescraping.app

import android.os.Bundle
import android.widget.*
import androidx.appcompat.app.AppCompatActivity
import okhttp3.*
import org.json.JSONObject
import java.io.IOException

class MainActivity : AppCompatActivity() {
    private lateinit var tvBalance: TextView
    private lateinit var tvEquity: TextView
    private lateinit var etBridgeUrl: EditText
    private val client = OkHttpClient()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        tvBalance = findViewById(R.id.tvBalance)
        tvEquity = findViewById(R.id.tvEquity)
        etBridgeUrl = findViewById(R.id.etBridgeUrl)

        findViewById<Button>(R.id.btnConnect).setOnClickListener { fetchAccount() }
    }

    private fun fetchAccount() {
        val url = etBridgeUrl.text.toString().trim() + "/account"
        client.newCall(Request.Builder().url(url).build()).enqueue(object : Callback {
            override fun onFailure(call: Call, e: IOException) {
                runOnUiThread {
                    Toast.makeText(this@MainActivity, "Connection failed: ${e.message}", Toast.LENGTH_SHORT).show()
                }
            }

            override fun onResponse(call: Call, response: Response) {
                val body = response.body?.string()
                runOnUiThread {
                    if (body != null) {
                        try {
                            val json = JSONObject(body)
                            tvBalance.text = "Balance: ${json.getString("balance")} ${json.getString("currency")}"
                            tvEquity.text = "Equity: ${json.getString("equity")}"
                        } catch (e: Exception) {
                            Toast.makeText(this@MainActivity, "Parse error", Toast.LENGTH_SHORT).show()
                        }
                    }
                }
            }
        })
    }
}