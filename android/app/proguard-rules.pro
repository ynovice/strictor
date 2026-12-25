# Keep kotlinx.serialization generated serializers.
-keepattributes *Annotation*, InnerClasses
-dontnote kotlinx.serialization.**
-keepclassmembers class com.strictor.mobile.** {
    *** Companion;
}
-keepclasseswithmembers class com.strictor.mobile.** {
    kotlinx.serialization.KSerializer serializer(...);
}
