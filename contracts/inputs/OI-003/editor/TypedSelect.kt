import com.kotlinorm.interfaces.KPojo
import com.kotlinorm.orm.select.db
import com.kotlinorm.orm.select.select
import kotlin.reflect.typeOf
data class SourceRow(var id: Int? = null) : KPojo
data class TargetRow(var id: Int? = null) : KPojo
fun typedProjection() {
    val direct = SourceRow().select<SourceRow, TargetRow> { it.id }.first()
    val named = SourceRow().db("archive").select<SourceRow, TargetRow>(typeOf<TargetRow>()) { it.id }.first()
    val checked: List<TargetRow> = listOf(direct, named)
    println(checked)
}