import com.kotlinorm.orm.select.select
fun previewProjection0() {
    val row = Person().select { [it.name.alias("previewLabel0")] }.first()
    val value: String? = row.previewLabel0
    println(value)
}