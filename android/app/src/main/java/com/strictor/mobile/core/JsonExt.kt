package com.strictor.mobile.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.longOrNull

/** Small helpers for working with untyped JSON ops, effects and AI payloads. */

fun JsonObject.str(key: String): String? {
    val e = this[key] ?: return null
    if (e is JsonNull) return null
    return (e as? JsonPrimitive)?.takeIf { it.isString }?.content
}

fun JsonObject.int(key: String): Int? {
    val e = this[key] ?: return null
    if (e is JsonNull) return null
    return (e as? JsonPrimitive)?.intOrNull
}

fun JsonObject.long(key: String): Long? {
    val e = this[key] ?: return null
    if (e is JsonNull) return null
    return (e as? JsonPrimitive)?.longOrNull
}

fun JsonObject.double(key: String): Double? {
    val e = this[key] ?: return null
    if (e is JsonNull) return null
    return (e as? JsonPrimitive)?.doubleOrNull
}

fun JsonObject.bool(key: String): Boolean? {
    val e = this[key] ?: return null
    if (e is JsonNull) return null
    return (e as? JsonPrimitive)?.booleanOrNull
}

fun JsonObject.obj(key: String): JsonObject? {
    val e = this[key]
    return if (e is JsonObject) e else null
}

fun JsonObject.arr(key: String): JsonArray? {
    val e = this[key]
    return if (e is JsonArray) e else null
}

fun JsonObject.stringList(key: String): List<String>? {
    val a = arr(key) ?: return null
    return a.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content }
}

fun JsonObject.intList(key: String): List<Int>? {
    val a = arr(key) ?: return null
    return a.map { (it as JsonPrimitive).intOrNull ?: return null }
}

fun JsonObject.has(key: String): Boolean = this.containsKey(key)

fun JsonElement.asStringOrNull(): String? = (this as? JsonPrimitive)?.takeIf { it.isString || it !is JsonNull }?.content

fun JsonElement.asIntOrNull(): Int? = (this as? JsonPrimitive)?.intOrNull

fun JsonElement.asDoubleOrNull(): Double? = (this as? JsonPrimitive)?.doubleOrNull

fun JsonElement.asBoolOrNull(): Boolean? = (this as? JsonPrimitive)?.booleanOrNull

fun jsonObjectOf(vararg pairs: Pair<String, JsonElement?>): JsonObject =
    JsonObject(pairs.mapNotNull { (k, v) -> if (v == null) k to JsonNull else k to v }.toMap())

fun jsonPrimitive(value: String?): JsonPrimitive = if (value == null) JsonNull else JsonPrimitive(value)
