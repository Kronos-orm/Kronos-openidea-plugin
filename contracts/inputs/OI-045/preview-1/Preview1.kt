import com.kotlinorm.orm.select.select
fun previewProjection1() {
    val row = Person().select { [it.name.alias("previewLabel1")] }.first()
    val value: String? = row.previewLabel1
    println(value)
}