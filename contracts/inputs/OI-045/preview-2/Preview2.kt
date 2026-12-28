import com.kotlinorm.orm.select.select
fun previewProjection2() {
    val row = Person().select { [it.name.alias("previewLabel2")] }.first()
    val value: String? = row.previewLabel2
    println(value)
}