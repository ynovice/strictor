package com.strictor.mobile.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter

object TimeUtil {
    private val HHMM = Regex("^(\\d{1,2}):(\\d{2})$")

    fun zone(): ZoneId = ZoneId.systemDefault()

    fun localDt(ts: Double): ZonedDateTime = Instant.ofEpochMilli((ts * 1000).toLong()).atZone(zone())

    fun dayStartTs(ts: Double): Double {
        val d = localDt(ts).toLocalDate().atStartOfDay(zone())
        return d.toInstant().toEpochMilli() / 1000.0
    }

    /** Start of the rolling 7-day window ending with today (inclusive). */
    fun weekStartTs(ts: Double): Double {
        val day = localDt(ts).toLocalDate().minusDays(6).atStartOfDay(zone())
        return day.toInstant().toEpochMilli() / 1000.0
    }

    fun tomorrowStartTs(ts: Double): Double {
        val day = localDt(ts).toLocalDate().plusDays(1).atStartOfDay(zone())
        return day.toInstant().toEpochMilli() / 1000.0
    }

    fun fmtHhmm(minutes: Int): String = "%02d:%02d".format(minutes / 60, minutes % 60)

    fun parseHhmm(value: Any?): Int {
        if (value !is String) throw FieldError("time_not_string")
        val m = HHMM.matchEntire(value.trim()) ?: throw FieldError("time_bad_format", mapOf("value" to value))
        val hh = m.groupValues[1].toInt()
        val mm = m.groupValues[2].toInt()
        if (hh !in 0..23 || mm !in 0..59) throw FieldError("time_out_of_range", mapOf("value" to value))
        return hh * 60 + mm
    }

    fun validDays(days: List<Int>?, allowEmpty: Boolean = false): List<Int> {
        if (days == null || (days.isEmpty() && !allowEmpty)) throw FieldError("days_not_list")
        val out = mutableListOf<Int>()
        for (d in days) {
            if (d !in 0..6) throw FieldError("day_not_int", mapOf("value" to d.toString()))
            if (d !in out) out.add(d)
        }
        return out.sorted()
    }

    fun validateWindow(win: WindowInterval?): WindowInterval {
        if (win == null) throw FieldError("window_not_object")
        val s = parseHhmm(win.start)
        val e = parseHhmm(win.end)
        if (s == e) throw FieldError("window_equal_bounds")
        return WindowInterval(fmtHhmm(s), fmtHhmm(e))
    }

    fun validateWindowJson(obj: JsonObject?): WindowInterval {
        if (obj == null) throw FieldError("window_not_object")
        val s = parseHhmm(obj.str("start"))
        val e = parseHhmm(obj.str("end"))
        if (s == e) throw FieldError("window_equal_bounds")
        return WindowInterval(fmtHhmm(s), fmtHhmm(e))
    }

    fun validateSchedule(schedule: List<ScheduleInterval>?): List<ScheduleInterval> {
        if (schedule == null) throw FieldError("schedule_not_list")
        if (schedule.size > 21) throw FieldError("too_many_intervals", mapOf("max" to "21"))
        return schedule.map { iv ->
            val days = validDays(iv.days)
            val s = parseHhmm(iv.start)
            val e = parseHhmm(iv.end)
            if (s == e) throw FieldError("interval_equal_bounds")
            ScheduleInterval(days, fmtHhmm(s), fmtHhmm(e))
        }
    }

    fun validateScheduleJson(raw: JsonArray?): List<ScheduleInterval> {
        if (raw == null) throw FieldError("schedule_not_list")
        val parsed = raw.map { item ->
            val o = item as? JsonObject ?: throw FieldError("interval_not_object")
            val daysArr = o.arr("days") ?: throw FieldError("days_not_list")
            val days = daysArr.map { (it as? JsonPrimitive)?.takeIf { p -> !p.isString }?.content?.toIntOrNull() ?: throw FieldError("day_not_int") }
            ScheduleInterval(days, o.str("start") ?: throw FieldError("time_not_string"), o.str("end") ?: throw FieldError("time_not_string"))
        }
        return validateSchedule(parsed)
    }

    fun minuteInWindow(minute: Int, win: WindowInterval?): Boolean {
        if (win == null) return true
        val s = parseHhmm(win.start)
        val e = parseHhmm(win.end)
        return if (s < e) minute in s until e else minute >= s || minute < e
    }

    fun scheduleMask(schedule: List<ScheduleInterval>): BooleanArray {
        val mask = BooleanArray(7 * 1440)
        for (iv in schedule) {
            val s = parseHhmm(iv.start)
            val e = parseHhmm(iv.end)
            val total = ((e - s) % 1440 + 1440) % 1440
            if (total == 0) continue
            for (d in iv.days) {
                var cur = d
                for (i in 0 until total) {
                    val minute = (s + i) % 1440
                    if (i > 0 && minute == 0) cur = (cur + 1) % 7
                    mask[cur * 1440 + minute] = true
                }
            }
        }
        return mask
    }

    fun maskSubset(a: BooleanArray, b: BooleanArray): Boolean {
        for (i in a.indices) if (a[i] && !b[i]) return false
        return true
    }

    fun todayAt(ts: Double): LocalDate = localDt(ts).toLocalDate()

    fun dayStartOf(date: LocalDate): Double = date.atStartOfDay(zone()).toInstant().toEpochMilli() / 1000.0

    fun dayLabel(day: Int): String = WEEKDAY_SHORT.getOrElse(day) { "?" }

    fun formatDays(days: List<Int>?): String {
        if (days == null || days.size == 7) return "ежедневно"
        if (days == listOf(0, 1, 2, 3, 4)) return "Пн–Пт"
        if (days == listOf(5, 6)) return "Сб–Вс"
        return days.sorted().joinToString(", ") { dayLabel(it) }
    }

    fun formatSchedule(schedule: List<ScheduleInterval>): String {
        if (schedule.isEmpty()) return "не заданы"
        return schedule.joinToString("; ") { "${formatDays(it.days)} ${it.start}–${it.end}" }
    }

    fun formatTs(ts: Double): String = localDt(ts).format(DateTimeFormatter.ofPattern("dd.MM.yyyy HH:mm"))

    fun formatTime(ts: Double): String = localDt(ts).format(DateTimeFormatter.ofPattern("HH:mm"))

    fun formatDate(ts: Double): String = localDt(ts).format(DateTimeFormatter.ofPattern("dd.MM"))

    fun formatDurationClock(totalSeconds: Double): String {
        val s = totalSeconds.coerceAtLeast(0.0).toLong()
        val h = s / 3600
        val m = (s % 3600) / 60
        val sec = s % 60
        return "%02d:%02d:%02d".format(h, m, sec)
    }

    fun formatMinutes(seconds: Double): String {
        val m = (seconds / 60.0).toInt()
        return "$m мин"
    }

    fun formatHoursMinutes(seconds: Double): String {
        val totalMin = (seconds / 60.0).toInt().coerceAtLeast(0)
        val h = totalMin / 60
        val m = totalMin % 60
        return when {
            h > 0 && m > 0 -> "$h ч $m мин"
            h > 0 -> "$h ч"
            else -> "$m мин"
        }
    }

    fun formatCooldownHours(hours: Double): String {
        val h = hours
        return if (h == h.toLong().toDouble()) "${h.toLong()} ч" else "${h.toString().trimEnd('0').trimEnd('.')} ч"
    }

    fun formatRemaining(seconds: Double): String {
        val s = seconds.coerceAtLeast(0.0).toLong()
        val d = s / 86400
        val h = (s % 86400) / 3600
        val m = (s % 3600) / 60
        val sec = s % 60
        return if (d > 0) "%d д %02d:%02d:%02d".format(d, h, m, sec) else "%02d:%02d:%02d".format(h, m, sec)
    }

    fun epochNow(): Double = System.currentTimeMillis() / 1000.0
}
