        import com.kotlinorm.annotations.Table
        import com.kotlinorm.interfaces.KPojo
        import com.kotlinorm.orm.select.select
        import com.kotlinorm.orm.select.where
        import com.kotlinorm.orm.select.qualify
        import com.kotlinorm.orm.join.join
        import com.kotlinorm.functions.bundled.exts.StringFunctions.length
        import com.kotlinorm.functions.bundled.exts.WindowFunctions.rowNumber
        import com.kotlinorm.functions.bundled.exts.PolymerizationFunctions.count
        import com.kotlinorm.functions.bundled.exts.PolymerizationFunctions.sum
        @Table("people") data class Person(
            var id: Int? = null, var name: String? = null, var companyId: Int? = null,
            var age: Long? = null, var createdAt: Long? = null,
            var tags: List<String?>? = null,
        ) : KPojo
        @Table("companies") data class Company(var id: Int? = null, var name: String? = null) : KPojo
        fun projection() {
            val row = Person()
    .select { [it.id.alias("uid"), it.name.alias("displayName"), it.age] }
    .where { it.id != null }
    .select { [it.uid.alias("recordId"), it.displayName] }
    .first()
val id: Int? = row.recordId
val name: String? = row.displayName
        }