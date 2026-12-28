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
            val row = Person().join(Company()) { person, company ->
    leftJoin { person.companyId == company.id }
        .select { [person.id.alias("uid"), company.name.alias("companyName")] }
}.first()
val uid: Int? = row.uid
val companyName: String? = row.companyName
        }