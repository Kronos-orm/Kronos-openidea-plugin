import com.kotlinorm.annotations.Table
import com.kotlinorm.interfaces.KPojo
import com.kotlinorm.orm.join.join
@Table("people") data class Person(var id: Int? = null, var companyId: Int? = null) : KPojo
@Table("companies") data class Company(var id: Int? = null) : KPojo
fun duplicate() {
    Person().join(Company()) { person, company ->
        leftJoin { person.companyId == company.id }.select { [person.id, company.id] }
    }
}