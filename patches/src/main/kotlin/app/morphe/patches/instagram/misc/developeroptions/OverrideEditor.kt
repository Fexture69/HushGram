/*
 * Copyright 2026 HushGram contributors
 * https://github.com/SysAdminDoc/HushGram
 */
package app.morphe.patches.instagram.misc.developeroptions

import app.morphe.patcher.patch.BytecodePatchContext
import app.morphe.patcher.patch.PatchException
import app.morphe.patches.instagram.misc.extension.EXTENSION_PACKAGE
import app.morphe.patches.instagram.misc.extension.classesHolding
import app.morphe.patches.instagram.misc.extension.loadsString
import app.morphe.patches.instagram.misc.extension.originalName
import app.morphe.patches.instagram.misc.settings.EXTENSION_ROOT
import com.android.tools.smali.dexlib2.AccessFlags
import com.android.tools.smali.dexlib2.Opcode
import com.android.tools.smali.dexlib2.iface.ClassDef
import com.android.tools.smali.dexlib2.iface.Method
import com.android.tools.smali.dexlib2.iface.instruction.FiveRegisterInstruction
import com.android.tools.smali.dexlib2.iface.instruction.Instruction
import com.android.tools.smali.dexlib2.iface.instruction.OffsetInstruction
import com.android.tools.smali.dexlib2.iface.instruction.OneRegisterInstruction
import com.android.tools.smali.dexlib2.iface.instruction.ReferenceInstruction
import com.android.tools.smali.dexlib2.iface.instruction.RegisterRangeInstruction
import com.android.tools.smali.dexlib2.iface.instruction.SwitchPayload
import com.android.tools.smali.dexlib2.iface.instruction.TwoRegisterInstruction
import com.android.tools.smali.dexlib2.iface.reference.MethodReference
import com.android.tools.smali.dexlib2.iface.reference.StringReference
import com.android.tools.smali.dexlib2.iface.reference.TypeReference

internal const val OVERRIDE_TITLE = "MetaConfig: Overrides"
internal const val OVERRIDE_BRIDGE = "$EXTENSION_PACKAGE/misc/DeveloperOptions;"
private const val MAIN = "Lcom/instagram/mainactivity/InstagramMainActivity;"
private const val MODAL = "Lcom/instagram/modal/ModalActivity;"
private const val IG_ACTIVITY = "Lcom/instagram/base/activity/IgFragmentActivity;"
private const val USER = "Lcom/instagram/common/session/UserSession;"
private const val ACTIVITY = "Landroidx/fragment/app/FragmentActivity;"
private const val FRAGMENT = "Landroidx/fragment/app/Fragment;"
private const val STRAIGHT_LINE_SCAN = 64
private val ACTIVITY_SUPERTYPES = setOf(
    ACTIVITY, "Landroid/app/Activity;", "Landroid/content/Context;", "Landroid/content/ContextWrapper;", "Ljava/lang/Object;",
)
private val STATIC_CALLS = setOf(Opcode.INVOKE_STATIC, Opcode.INVOKE_STATIC_RANGE)
private val VIRTUAL_CALLS = setOf(Opcode.INVOKE_VIRTUAL, Opcode.INVOKE_VIRTUAL_RANGE)
private val CONSTRUCTOR_CALLS = setOf(Opcode.INVOKE_DIRECT, Opcode.INVOKE_DIRECT_RANGE)
private val TERMINAL_OPCODES = setOf(
    Opcode.RETURN_VOID, Opcode.RETURN, Opcode.RETURN_OBJECT, Opcode.RETURN_WIDE, Opcode.THROW,
    Opcode.PACKED_SWITCH, Opcode.SPARSE_SWITCH,
)

internal data class OverrideEditor(
    val getter: String,
    val factory: String,
    val fragment: String,
    val present: String,
    val isVirtualPresenter: Boolean = false,
    val factoryIsConstructor: Boolean = false,
)

/** One way the native branch can build the object its navigation presenter takes. */
private data class FactoryCandidate(
    val start: Int,
    val call: Int,
    val reference: MethodReference,
    val isConstructor: Boolean,
) {
    /** The type the factory produces: its return type, or the class a constructor initializes. */
    val made: String get() = if (isConstructor) reference.definingClass else reference.returnType
}

/** Resolve the editor's own native branch and session accessor, without shortened class names. */
internal fun BytecodePatchContext.findOverrideEditor(): OverrideEditor {
    val found = mutableListOf<Method>()
    val editors = mutableSetOf<String>()
    var hasBridge = false
    val titled = classesHolding(OVERRIDE_TITLE).mapTo(HashSet()) { it.type }
    classDefForEach { clazz ->
        if (clazz.type == OVERRIDE_BRIDGE) hasBridge = true
        if (clazz.originalName() == "QuickExperimentEditFragment") editors += clazz.type
        if (clazz.type in titled && !clazz.type.startsWith(EXTENSION_ROOT)) clazz.methods.filterTo(found) { method ->
            method.implementation?.instructions?.any {
                ((it as? ReferenceInstruction)?.reference as? StringReference)?.string == OVERRIDE_TITLE
            } == true
        }
    }
    // 450 asks a pool of shared strings for the keys, and which ones differs by build: 385611438
    // loads TITLE_KEY itself, 385611395 and 385611400 pool it too (#77).
    found.retainAll { loadsString(it, "TITLE_KEY") && loadsString(it, "IS_OVERRIDE_KEY") }
    if (!hasBridge) editorRefuse("extension has no override bridge class")
    val branch = found.singleOrNull() ?: editorRefuse("expected one native override branch, found ${found.size}")
    val code = branch.implementation!!.instructions.toList()
    val title = code.indices.singleOrNull {
        ((code[it] as? ReferenceInstruction)?.reference as? StringReference)?.string == OVERRIDE_TITLE
    } ?: editorRefuse("native override title is ambiguous")
    val newEditor = (maxOf(0, title - 9) until title).singleOrNull { index ->
        code[index].opcode == Opcode.NEW_INSTANCE &&
            ((code[index] as? ReferenceInstruction)?.reference as? TypeReference)?.type in editors
    } ?: editorRefuse("native override branch has no unique edit fragment")
    val fragment = ((code[newEditor] as ReferenceInstruction).reference as TypeReference).type
    val clazz = classDefBy(fragment)
    if (!AccessFlags.PUBLIC.isSet(clazz.accessFlags) || clazz.methods.count {
            it.name == "<init>" && it.parameterTypes.isEmpty() && AccessFlags.PUBLIC.isSet(it.accessFlags)
        } != 1) editorRefuse("edit fragment has no public empty constructor")

    val session = classDefBy(USER).superclass ?: editorRefuse("user session has no base session")
    val mainGetter = classDefBy(MAIN).methods.filter {
        it.parameterTypes.isEmpty() && it.returnType == session && it.isPublicInstance()
    }.singleOrNull() ?: editorRefuse("main activity has no unique session accessor")
    val getter = classDefBy(IG_ACTIVITY).methods.singleOrNull {
        it.name == mainGetter.name && it.parameterTypes.isEmpty() && it.returnType == session && it.isPublicInstance()
    } ?: editorRefuse("native activity has no matching session accessor")
    val modalSupported = getter.implementation?.instructions?.any {
        val ref = (it as? ReferenceInstruction)?.reference
        ref?.toString()?.startsWith("$MODAL->") == true
    } == true || classDefBy(MODAL).methods.any {
        it.name == getter.name && it.parameterTypes.isEmpty() && it.returnType == session && it.isPublicInstance()
    }
    if (!modalSupported) editorRefuse("native session accessor doesn't support modal activities")

    // 459 can schedule more instructions between the factory and the editor, make the call a range
    // invoke, widen a session parameter to a supertype, put another matching static nearby, or inline
    // the factory into a new-instance of the navigation object. Find candidates in the surrounding
    // straight-line block and let the native object flow pick the one.
    val factoryCandidates = mutableListOf<FactoryCandidate>()
    var factoryScan = newEditor - 1
    var factoryCount = 0
    while (factoryScan >= 0 && factoryCount < STRAIGHT_LINE_SCAN) {
        val instruction = code[factoryScan]
        if (instruction.stopsStraightLine()) break
        val reference = (instruction as? ReferenceInstruction)?.reference as? MethodReference
        if (reference != null && reference.parameterTypes.size == 2 &&
            reference.parameterTypes[0].toString().let { it in ACTIVITY_SUPERTYPES || isSubtypeOf(ACTIVITY, it) } &&
            reference.parameterTypes[1].toString().let { it == USER || isSubtypeOf(USER, it) }
        ) {
            if (instruction.opcode in STATIC_CALLS && reference.returnType.startsWith("L")) {
                factoryCandidates += FactoryCandidate(factoryScan, factoryScan, reference, isConstructor = false)
            } else if (instruction.opcode in CONSTRUCTOR_CALLS && reference.name == "<init>") {
                val receiver = instruction.nativeArguments().firstOrNull()
                val created = receiver?.let { newInstanceFor(code, factoryScan, it, reference.definingClass) }
                if (created != null) {
                    factoryCandidates += FactoryCandidate(created, factoryScan, reference, isConstructor = true)
                }
            }
        }
        factoryScan--
        factoryCount++
    }
    if (factoryCandidates.isEmpty()) editorRefuse("override branch has no unique navigation factory")

    data class PresenterCandidate(val index: Int, val reference: MethodReference, val isVirtual: Boolean)

    fun acceptsFragment(type: String) = type == FRAGMENT || type == fragment ||
        type == "Ljava/lang/Object;" || isSubtypeOf(fragment, type)

    fun presentersFor(factory: FactoryCandidate): List<PresenterCandidate> {
        val made = factory.made
        val found = mutableListOf<PresenterCandidate>()
        var index = title + 1
        var scanned = 0
        while (index < code.size && scanned < STRAIGHT_LINE_SCAN) {
            val instruction = code[index]
            if (instruction.stopsStraightLine()) break
            val reference = (instruction as? ReferenceInstruction)?.reference as? MethodReference
            if (reference != null) {
                val parameters = reference.parameterTypes.map(Any::toString)
                if (instruction.opcode in STATIC_CALLS && parameters.size == 2 &&
                    acceptsFragment(parameters[0]) &&
                    (parameters[1] == made || isSubtypeOf(made, parameters[1])) &&
                    reference.returnType == "V"
                ) {
                    found += PresenterCandidate(index, reference, isVirtual = false)
                } else if (instruction.opcode in VIRTUAL_CALLS && parameters.size == 1 &&
                    acceptsFragment(parameters[0]) && isSubtypeOf(made, reference.definingClass) &&
                    reference.returnType == "V"
                ) {
                    found += PresenterCandidate(index, reference, isVirtual = true)
                }
            }
            index++
            scanned++
        }
        return found
    }

    val candidates = factoryCandidates.flatMap { factory ->
        presentersFor(factory).map { presenter -> factory to presenter }
    }
    if (candidates.isEmpty()) editorRefuse("override branch has no unique navigation presenter")
    val failures = mutableListOf<String>()
    val proven = candidates.filter { (factory, presenter) ->
        val failure = branch.nativeObjectFailure(code, factory, newEditor, presenter.index, fragment, presenter.isVirtual)
        if (failure != null) failures += failure
        failure == null
    }
    val chosen = when (proven.size) {
        1 -> proven.single()
        0 -> editorRefuse(failures.firstOrNull() ?: "override branch has no unique navigation factory")
        else -> editorRefuse("override branch has no unique navigation factory")
    }
    val (factory, presenter) = chosen

    val factoryOwner = classDefByOrNull(factory.reference.definingClass)
    val factoryPublic = factoryOwner != null && AccessFlags.PUBLIC.isSet(factoryOwner.accessFlags) &&
        if (factory.isConstructor) {
            !AccessFlags.ABSTRACT.isSet(factoryOwner.accessFlags) && !AccessFlags.INTERFACE.isSet(factoryOwner.accessFlags) &&
                factoryOwner.methods.any {
                    it.name == "<init>" && it.returnType == "V" && AccessFlags.PUBLIC.isSet(it.accessFlags) &&
                        it.parameterTypes.map(Any::toString) == factory.reference.parameterTypes.map(Any::toString)
                }
        } else {
            factoryOwner.methods.any {
                it.name == factory.reference.name && it.returnType == factory.reference.returnType &&
                    AccessFlags.PUBLIC.isSet(it.accessFlags) && AccessFlags.STATIC.isSet(it.accessFlags) &&
                    it.parameterTypes.map(Any::toString) == factory.reference.parameterTypes.map(Any::toString)
            }
        }
    if (!factoryPublic) {
        editorRefuse(if (factory.isConstructor) "native navigation reference isn't public constructor" else "native navigation reference isn't public static")
    }

    val present = presenter.reference
    val presentOwner = classDefByOrNull(present.definingClass) ?: editorRefuse("native navigation presenter class isn't public")
    if (!AccessFlags.PUBLIC.isSet(presentOwner.accessFlags)) {
        editorRefuse("native navigation presenter class isn't public")
    }
    if (!hasMatchingMethod(present.definingClass, present.name, present.parameterTypes, present.returnType, presenter.isVirtual)) {
        editorRefuse(if (presenter.isVirtual) "native navigation reference isn't public instance" else "native navigation reference isn't public static")
    }

    // Refuse a missing bridge before the Home handler can be changed.
    overrideStub()
    return OverrideEditor(
        "$IG_ACTIVITY->${getter.name}()$session",
        factory.reference.toString(),
        fragment,
        present.toString(),
        presenter.isVirtual,
        factory.isConstructor,
    )
}

/** The new-instance whose uninitialized object [receiver] carries to the constructor call at [call], or null. */
private fun newInstanceFor(code: List<Instruction>, call: Int, receiver: Int, definingClass: String): Int? {
    val carried = mutableSetOf(receiver)
    var index = call - 1
    var scanned = 0
    while (index >= 0 && scanned < STRAIGHT_LINE_SCAN) {
        val instruction = code[index]
        if (instruction.stopsStraightLine()) return null
        if (instruction.opcode == Opcode.MOVE_OBJECT || instruction.opcode == Opcode.MOVE_OBJECT_FROM16 ||
            instruction.opcode == Opcode.MOVE_OBJECT_16
        ) {
            val move = instruction as TwoRegisterInstruction
            if (move.registerA in carried) {
                carried.remove(move.registerA)
                carried.add(move.registerB)
            }
        } else if (instruction.opcode.setsRegister()) {
            val written = (instruction as OneRegisterInstruction).registerA
            val wide = instruction.opcode.setsWideRegister()
            if (written in carried || (wide && written + 1 in carried)) {
                if (instruction.opcode == Opcode.NEW_INSTANCE && written in carried) {
                    val type = (instruction as? ReferenceInstruction)?.reference as? TypeReference
                    return index.takeIf { type?.type == definingClass }
                }
                return null
            }
        }
        index--
        scanned++
    }
    return null
}

private fun BytecodePatchContext.isSubtypeOf(type: String, expectedSupertype: String): Boolean {
    if (type == expectedSupertype) return true
    var current: String? = type
    val seen = mutableSetOf<String>()
    while (current != null) {
        if (!seen.add(current)) break
        val clazz = classDefByOrNull(current) ?: break
        if (clazz.superclass == expectedSupertype || clazz.interfaces.contains(expectedSupertype)) return true
        current = clazz.superclass
    }
    return false
}

private fun BytecodePatchContext.hasMatchingMethod(
    definingClass: String,
    name: String,
    parameterTypes: List<CharSequence>,
    returnType: String,
    isVirtual: Boolean,
): Boolean {
    var current: ClassDef? = classDefByOrNull(definingClass)
    while (current != null) {
        if (current.methods.any {
                it.name == name && it.parameterTypes.map(Any::toString) == parameterTypes.map(Any::toString) &&
                    it.returnType == returnType && AccessFlags.PUBLIC.isSet(it.accessFlags) &&
                    (AccessFlags.STATIC.isSet(it.accessFlags) != isVirtual)
            }) return true
        current = current.superclass?.let { classDefByOrNull(it) }
    }
    return false
}

private fun Method.isPublicInstance() = AccessFlags.PUBLIC.isSet(accessFlags) && !AccessFlags.STATIC.isSet(accessFlags)

private enum class NativeObject { NAVIGATION, NEW_EDITOR, EDITOR }

/** Why one native straight-line branch doesn't present its initialized editor and factory result, or null if it does. */
private fun Method.nativeObjectFailure(
    code: List<Instruction>,
    factory: FactoryCandidate,
    editor: Int,
    present: Int,
    fragment: String,
    isVirtual: Boolean,
): String? {
    val addresses = IntArray(code.size + 1)
    code.forEachIndexed { index, instruction -> addresses[index + 1] = addresses[index] + instruction.codeUnits }
    fun entersBranch(address: Int) = address > addresses[factory.start] && address <= addresses[present]
    for ((index, instruction) in code.withIndex()) {
        if (index in factory.start..present) {
            if (instruction is OffsetInstruction || instruction.opcode in TERMINAL_OPCODES) {
                return "native override object flow isn't straight-line"
            }
        } else if (instruction is OffsetInstruction) {
            val target = addresses[index] + instruction.codeOffset
            if (entersBranch(target)) return "another branch enters native override object flow"
            if (instruction.opcode == Opcode.PACKED_SWITCH || instruction.opcode == Opcode.SPARSE_SWITCH) {
                val payload = addresses.indexOf(target).takeIf { it in code.indices }?.let { code[it] as? SwitchPayload }
                    ?: return "native branch has an unreadable switch"
                if (payload.switchElements.any { entersBranch(addresses[index] + it.offset) }) {
                    return "a switch enters native override object flow"
                }
            }
        }
    }
    if (implementation!!.tryBlocks.any { block -> block.exceptionHandlers.any { entersBranch(it.handlerCodeAddress) } }) {
        return "an exception handler enters native override object flow"
    }
    val objects = mutableMapOf<Int, NativeObject>()
    val from: Int
    if (factory.isConstructor) {
        val created = code.getOrNull(factory.start)
        val type = ((created as? ReferenceInstruction)?.reference as? TypeReference)?.type
        if (created?.opcode != Opcode.NEW_INSTANCE || type != factory.reference.definingClass) {
            return "native navigation constructor has no created instance"
        }
        objects[(created as OneRegisterInstruction).registerA] = NativeObject.NAVIGATION
        from = factory.start + 1
    } else {
        val result = code.getOrNull(factory.call + 1)?.takeIf { it.opcode == Opcode.MOVE_RESULT_OBJECT } as? OneRegisterInstruction
            ?: return "native navigation factory result isn't retained"
        objects[result.registerA] = NativeObject.NAVIGATION
        from = factory.call + 2
    }
    for (index in from..present) {
        val instruction = code[index]
        if (index == present) {
            val args = instruction.nativeArguments()
            val valid = if (isVirtual) {
                args.size == 2 && objects[args[0]] == NativeObject.NAVIGATION && objects[args[1]] == NativeObject.EDITOR
            } else {
                args.size == 2 && objects[args[0]] == NativeObject.EDITOR && objects[args[1]] == NativeObject.NAVIGATION
            }
            if (!valid) {
                return "native presenter doesn't receive the constructed editor and factory result"
            }
            break
        }
        if (index == factory.call && factory.isConstructor) {
            val reference = (instruction as? ReferenceInstruction)?.reference as? MethodReference
            val receiver = instruction.nativeArguments().firstOrNull()
            if (reference != factory.reference || receiver == null || objects[receiver] != NativeObject.NAVIGATION) {
                return "native navigation constructor initializes another object"
            }
            continue
        }
        if (instruction.opcode in setOf(Opcode.MOVE_OBJECT, Opcode.MOVE_OBJECT_FROM16, Opcode.MOVE_OBJECT_16)) {
            val move = instruction as TwoRegisterInstruction
            val origin = objects[move.registerB]
            objects.remove(move.registerA)
            if (origin != null) objects[move.registerA] = origin
            continue
        }
        if (instruction.opcode == Opcode.CHECK_CAST) continue
        if (instruction.opcode.setsRegister()) {
            val written = (instruction as OneRegisterInstruction).registerA
            objects.remove(written)
            if (instruction.opcode.setsWideRegister()) objects.remove(written + 1)
        }
        if (index == editor) objects[(instruction as OneRegisterInstruction).registerA] = NativeObject.NEW_EDITOR
        val reference = (instruction as? ReferenceInstruction)?.reference as? MethodReference
        if (instruction.opcode in CONSTRUCTOR_CALLS &&
            reference?.definingClass == fragment && reference.name == "<init>" && reference.parameterTypes.isEmpty()
        ) {
            val receiver = instruction.nativeArguments().singleOrNull()
            if (objects[receiver] != NativeObject.NEW_EDITOR) return "native editor constructor has another receiver"
            objects.replaceAll { _, origin -> if (origin == NativeObject.NEW_EDITOR) NativeObject.EDITOR else origin }
        }
    }
    return null
}

private fun Instruction.stopsStraightLine(): Boolean =
    this is OffsetInstruction || this is SwitchPayload || opcode in TERMINAL_OPCODES

private fun Instruction.nativeArguments(): List<Int> = when (this) {
    is RegisterRangeInstruction -> (startRegister until startRegister + registerCount).toList()
    is FiveRegisterInstruction -> listOf(registerC, registerD, registerE, registerF, registerG).take(registerCount)
    else -> editorRefuse("native call has unreadable argument registers")
}

private fun BytecodePatchContext.overrideStub() = mutableClassDefBy(OVERRIDE_BRIDGE).methods.singleOrNull {
    it.name == "openOverridesNative" && it.parameterTypes.map(Any::toString) == listOf("Ljava/lang/Object;") &&
        it.returnType == "I" && AccessFlags.STATIC.isSet(it.accessFlags)
} ?: editorRefuse("extension has no unique override bridge")

/** Puts in the editor body [prepareOverrideEditor] assembled. */
internal fun BytecodePatchContext.fillOverrideEditor(editor: OverrideEditor) = putStubs(prepareOverrideEditor(editor))

/** Only a current logged-in Home/modal host can supply the native editor's session. Assembles, changes nothing. */
internal fun BytecodePatchContext.prepareOverrideEditor(editor: OverrideEditor): PreparedStubs {
    val presentCall = if (editor.isVirtualPresenter) {
        "invoke-virtual { v1, v0 }, ${editor.present}"
    } else {
        "invoke-static { v0, v1 }, ${editor.present}"
    }
    val factoryCall = if (editor.factoryIsConstructor) {
        val type = editor.factory.substringBefore("->")
        "            new-instance v1, $type\n            invoke-direct { v1, p0, v0 }, ${editor.factory}"
    } else {
        "            invoke-static { p0, v0 }, ${editor.factory}\n            move-result-object v1"
    }
    return prepareStubs(listOf(overrideStub()), listOf(6 to """
            instance-of v0, p0, $MAIN
            if-nez v0, :session
            instance-of v0, p0, $MODAL
            if-eqz v0, :unavailable
            :session
            check-cast p0, $IG_ACTIVITY
            invoke-virtual { p0 }, ${editor.getter}
            move-result-object v0
            instance-of v1, v0, $USER
            if-eqz v1, :unavailable
            check-cast v0, $USER
$factoryCall
            new-instance v0, ${editor.fragment}
            invoke-direct { v0 }, ${editor.fragment}-><init>()V
            new-instance v2, Landroid/os/Bundle;
            invoke-direct { v2 }, Landroid/os/Bundle;-><init>()V
            const-string v3, "TITLE_KEY"
            const-string v4, "$OVERRIDE_TITLE"
            invoke-virtual { v2, v3, v4 }, Landroid/os/BaseBundle;->putString(Ljava/lang/String;Ljava/lang/String;)V
            const-string v3, "IS_OVERRIDE_KEY"
            const/4 v4, 0x1
            invoke-virtual { v2, v3, v4 }, Landroid/os/BaseBundle;->putBoolean(Ljava/lang/String;Z)V
            invoke-virtual { v0, v2 }, Landroidx/fragment/app/Fragment;->setArguments(Landroid/os/Bundle;)V
            $presentCall
            const/4 v0, 0x1
            return v0
            :unavailable
            const/4 v0, 0x0
            return v0
        """.trimIndent()), ::editorRefuse)
}

private fun editorRefuse(detail: String): Nothing = throw PatchException("Open developer options: $detail")
