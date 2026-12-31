# Automatic Control Rig

[Русский](CONTROLS.ru.md) · [Install both components](README.md#install-160) · [Add a sound](TIMELINE.md#timeline-sounds)

Try a short shot where a character picks up a sword. **IK** lets you place a hand or a foot at a target. **FK** lets you rotate a limb from the shoulder or hip. Each limb has its own switch.

## Create your first rig

1. In Studio, select a standard R6 or R15 character. Send it to Blender as a single rig or as an actor in a cutscene.
2. In Blender, select the imported armature. Open the 3D Viewport sidebar with **N** and select **Roblox**.
3. Under **Automatic Control Rig**, press **Generate R6 Controls** or **Generate R15 Controls**. Do this on a fresh import before posing, animating or adding constraints. The generator expects the standard skeleton with 7 bones for R6 or 16 for R15.
4. In **Pose Mode**, choose **IK** beside **Right arm**. Select the green hand frame. Press **G**, move the mouse and click to confirm. Press **I** to record the pose. Move forward 15 frames, move the hand and key it again.
5. Play the shot with **Space**. Try **FK** to swing the arm from the shoulder. When the rig has an action or Auto Keying is enabled, switching IK/FK inserts keys. Switch on a whole frame outside NLA.

### Which control should I grab?

| Control | Try this |
| --- | --- |
| Large floor ring | Move or rotate the entire character. Use Cinematic Mode to export root motion. |
| Body outline | Lower the pelvis to crouch. Feet in IK stay planted within reach. |
| Blue frame | Move the shoulder or hip with **G**. |
| Green frame | Move the hand or foot with **G**. Rotate it with **R** on R15. |
| Diamond | Aim an elbow or knee. Enable **Show IK poles** if needed. Keep the diamond away from the line between the two targets. |
| Head ring | Rotate the head with **R**. |

**R6** has rigid one-piece limbs. Select the lower frame and press **R**, then **Z**, to twist the block around its length. The upper frame only moves. Shift-select both frames and use **G** to carry them together or **R** with **Median Point** to rotate around their midpoint.

Press **I** with both frames selected to key the bend direction along with the two targets. Blender includes the `RRB.Pair` helper in the selection. For R6 controls created in 1.5.0, select the armature and click **Update R6 controls** once.

**R15** has separate elbows, knees, hands and feet. Turn the upper torso outline with **R**.

**R6 and R15.** In **IK Hands**, choose **Stay Put** to rest a hand on a table or **Follow Torso** to hold a sword in front of the chest. The switch keeps the current pose and can be keyed. It affects both IK hands and their poles. FK arms always follow the torso. If a target is out of reach the limb straightens.

## Pick up the sword

1. Add the sword as a moving prop in Studio and import the scene into Blender. Choose the sword in the viewport or in **Animated objects** to show its attachment controls.
2. At the pickup frame choose **Target** and **Bone / Body Part**. The right hand control `RRB.IK.Arm.R` resolves to `Right Arm` on R6 or `RightHand` on R15, so the sword stays attached through IK/FK changes.
3. Leave **Entire Scene** off for a pickup. Click **Attach / change**. Use **G** and **R** directly in the viewport to adjust the grip, then press **I** in the viewport.
4. To pass the sword, move to the handoff frame, select the other hand and click **Attach / change** again. To drop it, choose **Release** and animate its path. The small action icon beside the attachment button shows the timing.

## Use a different rig

Already have a custom IK/FK rig? Keep your original Blender file. In Cinematic Mode you can change the source of one actor without rebuilding the whole shot.

1. In **Rigs and bones**, find the actor and click **Source and bones**.
2. Under **Blender armature**, choose the skeleton that moves the body parts. For example, if a control rig drives a second armature with the Roblox joints, choose that second armature.
3. Check the suggested matches. Assign missing bones individually. Use **Skip** only for optional parts you intend to leave out. Each mapped part needs its own bone.
4. Confirm, scrub the timeline and check the wrists, feet, prop and camera. Use **Original rig** to restore the imported source. Changing the source keeps the animation on its original armature.
5. For a player role, open **Player**, choose **Player rig**, review **Bone mapping** if shown and press **Use player rig**. For an external R15 or custom Motor6D setup, choose the corresponding imported skeleton under **Target Roblox rig**.

## Send the result back

Export the imported actor or the complete cutscene. The bridge samples the final Roblox joint poses. Helpers, constraints and IK handles stay in Blender. In Studio choose **Update scene** for an existing shot. Keep the original `.blend` to edit the controls later. Installing the update leaves existing rigs untouched.

If the generate button is missing, check that you selected the armature instead of a mesh. For a rig with extra bones or existing animation, use the mapping workflow above or import a clean rig into a separate scene. Keep your animated copy.
