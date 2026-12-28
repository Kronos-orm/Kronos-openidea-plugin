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
            val row0 = Person().select { [it.id.alias("uid0")] }.first()
val value0: Int? = row0.uid0
val row1 = Person().select { [it.id.alias("uid1")] }.first()
val value1: Int? = row1.uid1
val row2 = Person().select { [it.id.alias("uid2")] }.first()
val value2: Int? = row2.uid2
val row3 = Person().select { [it.id.alias("uid3")] }.first()
val value3: Int? = row3.uid3
val row4 = Person().select { [it.id.alias("uid4")] }.first()
val value4: Int? = row4.uid4
val row5 = Person().select { [it.id.alias("uid5")] }.first()
val value5: Int? = row5.uid5
val row6 = Person().select { [it.id.alias("uid6")] }.first()
val value6: Int? = row6.uid6
val row7 = Person().select { [it.id.alias("uid7")] }.first()
val value7: Int? = row7.uid7
val row8 = Person().select { [it.id.alias("uid8")] }.first()
val value8: Int? = row8.uid8
val row9 = Person().select { [it.id.alias("uid9")] }.first()
val value9: Int? = row9.uid9
println(row9.uid9)
        }