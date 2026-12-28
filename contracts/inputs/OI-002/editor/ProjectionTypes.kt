import com.kotlinorm.annotations.Table
import com.kotlinorm.interfaces.KPojo
import com.kotlinorm.orm.select.select
@Table("people") data class Person(var id: Int? = null, var name: String? = null) : KPojo
fun projection() {
    val row = Person().select { [it.id.alias("uid"), it.name] }.first()
    val uid: Int? = row.uid
    val name: String? = row.name
    println(uid to name)
}