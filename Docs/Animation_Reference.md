# Freedom Forge · Animation reference (WWE 2K26)

What the game's animation definitions (`wwe.adefs`) contain, how a move's animations fit together, and what every event means.
Everything marked **verified** was checked against the game files; anything marked **inferred** or **unknown** is not confirmed.

Source: `wwe.adefs` with SHA-256 `f3b1f5b397f693d0baf4ace06f7a1b1f7038b6c51c7d210f1c3c9d2a59063046` (the file Forge has cached). Generated 2026-12-11.

## 1. How a move's animations are organised

* A move in the move list (`CAMMoveData.jsfb`) points at **one animation node** by hash (FNV-1a 64 of the node's name). **Verified.**
* Numbered nodes are named `<move>_<variant>_<side>_<branch>`, e.g. `58214_7_1_0`. **Verified.**
  * **side 0 = Attacker** (the wrestler doing the move), **side 1 = Defender** (the one receiving it). Both play at the same time as a pair.
  * **variant** = one version of the move (start, hold, escape, reversal…). See section 2.
  * **branch** is almost always 0.
* Named nodes (e.g. `Atk_MidRope_Draped_RunningAtk_Hit`) are game-authored groups and states with descriptive names.
* Nodes are **states** (one clip plus events) or **groups** (a list of nodes plus rules for picking one).

### How nodes link to other nodes (verified on 65,055 states and 7,458 groups)

| Link | Where it lives | Meaning |
|---|---|---|
| Group members | group `members` | Nodes the group can play |
| Selector candidates | group selectors | Which member is chosen, with weights or ranges |
| "When coming from" | selector `bargs` | The selector only applies after that node |
| Paired animation | state `sync` | The partner's animation (attacker ↔ defender) |
| Transition | state `trans1`, key `73edde33` | A node this state can blend into; `8ae38afe` = blend frames |

Selector kinds (meanings **inferred** from their data shape, not documented by the game):

| Kind | Shown as |
|---|---|
| `4bff8647` | Random pick by weight (shown as %) |
| `eb7ad409` | Pick by a game value range (value id is raw) |
| `2f05210f` | Pick by input range |
| `1a8aecaf` | Pick by input |
| `76a50fdc` | First that fits, otherwise a default |
| `f342c816` | Plays the listed node |

## 2. What each variant number means

Variant numbers **do not mean the same thing in every move**. Forge only names a variant when the game data shows what it is, in this order:

1. A move-list name that points at it (e.g. `Neck Crank - Escape`).
2. Named game groups that pick it (e.g. a `Rev_…` group means Reversal).
3. The submission layout below.
4. Numbers the game names consistently across the whole move list (below).

### Submissions (verified on all 160 submission families)

Every submission has variants 0, 1, 2, 4, 6, 7:

| Variant | Meaning | Evidence |
|---|---|---|
| 0 | Start (apply hold) | first version; move list names it after the hold |
| 1 | Hold (loop) | move list names: `- Loop` |
| 2 | Mid-hold (stays locked in) | never ends the hold (no EndState / SyncOff / Breakout) |
| 4 | Tap out | defender plays mat-strike / body-slap tap sounds in 126 of 160; attacker → StateNavigation, defender → StateRecoverySelect |
| 6 | Cancel (attacker lets go) | ends the hold like 4: attacker ends standing → StateNavigation, defender ends lying (Supine/Prone) → StateRecoverySelect. 0 of 160 have tap sounds, none have pin events, none have rope/referee sounds, so it is the attacker cancelling the submission, not a tap-out, pin or rope break. Shorter than the tap-out. (Name is the best reading of the data; the game doesn't label it.) |
| 7 | Escape | move list names: `- Escape` |

### Across the whole move list

| Variant | Meaning | Evidence (named moves on that number) |
|---|---|---|
| 90–95 | Reversal | 214 of 215 say "Reversal" |
| 100 | Reversal | 19 of 20 say "Reversal" |
| 10 | Paired (sync) | 54 of 59 say "sync" |

Unnamed moves on these numbers are `TBD` or blank, so nothing contradicts this. Every other number is shown as "Variant N · not named in the game files".

## 3. Events

Each event in a state has a **hash = FNV-1a 64 of its name** (verified), a numeric id, a trigger **frame** (verified: 103,504 trigger values all fall inside their clip length), and arguments.
The ADEF carries its own event catalog (`tnve` section) with 774 events. The tables below are that catalog. Descriptions are the game's own text; blank means the game gives none.

Forge's "How it plays" panel summarises a few events in plain words:

| Event | Shown as |
|---|---|
| Enable_Reversal → Disable_Reversal | Minor reversal window f–f |
| MajorReversal_Start → _End | Major reversal window |
| PerfectReversalStart | Perfect reversal timing |
| ReversalInterrupt | Successful reversal fires here |
| Attack | Damage applied |
| AttackOn | Attack can connect |
| SyncOff | Sync between wrestlers ends |
| Breakout | Can be interrupted from |
| EndState | When it ends, goes to … |
| PinBranchStart / MakePinMiniGame | Pin branch / pin minigame |
| WeaponBreakOkStart → End | Weapons/tables can break |
| AudioSFX with mat-strike / body-slap sounds | Tapping sounds |

### Named values in event arguments

Hash-valued arguments are FNV-1a 64 of a name. Forge resolves them from `engine/adef_hash_names.json` (names found in CAMMoveData, the ADEF, the game exe, and `State`+word combinations).

| Argument | Uses resolved | Names |
|---|---|---|
| SetPose → Pose | 139,919 / 139,919 (100%) | `Stand`, `Supine`, `Kneel`, `Prone`, `Airborne_Head_Up`, `AllFours`, `Seated`, `Airborne_Supine`, `BentOver`, `Airborne_Prone`, `Airborne_Head_Down`, `Apron_In`, `Corner_Lean_In`, `TopRope_Stand_In` |
| EndState → State | 34,204 / 34,533 (99%) | `StateNavigation`, `StateRecoverySelect`, `AutoResolve`, `StateTopRopeIdle`, `StateLadderIdle`, `StateSeatedPositionLoop`, `StateMidRopeIdle`, `StateApron`, `StateBarricadeNav`, `StateLadderBridgeGroggy`, `StateLedgeFall`, `StateLedgeTeeter`, `StateAnimWait`, `StateSedanIdle` |
| SetPlace → Place | 5,522 / 5,554 (99%) | `Ring`, `Arena`, `Apron`, `Corner`, `Trench` |
| SetPinType → Pin Type | 944 / 944 (100%) | `Pin_Lateral_Press`, `Pin_Back_Leghook`, `Pin_Forearm_Press`, `Pin_Lateral_Press_PostureUp`, `Pin_Rana`, `Pin_Foot_Press` |
| PropTake → Prop Name | 943 / 1,113 (85%) | `TrashCan`, `Microphone`, `Belt`, `Chair`, `Ladder`, `table`, `Table`, `StopSign`, `kendo`, `Kendo`, `Football`, `Megaphone`, `SteelSteps`, `Trombone` |
| ChangePropState → State | 34 / 34 (100%) | `RingIn`, `Closed`, `Opened`, `Ground`, `Occupied` |
| WeaponSubStateStart → Sub State | 19 / 19 (100%) | `Lean_Wall`, `Set_Table`, `Set_Floor`, `Table_1Leg_Front`, `Table_1Leg_Back`, `Uncontrolled_LadderOpen`, `Initial_Placement` |
| LookAtStart → Bone | 121 / 121 (100%) | `J_Chest`, `J_Head` |
| HistoryEvent → Event | 24 / 24 (100%) | `RunInNotice`, `HockeyFightFinish` |

EndState meanings shown in Forge: `StateNavigation` = back to normal play, `StateRecoverySelect` = down and recovering, `AutoResolve` = auto-resolve; others are shown by name (e.g. top rope idle, ladder idle).

Not resolved: Expression values (not needed), about 1% of EndState uses, most Attack hit descriptors. Numbered selector inputs (`#35` etc.) are still raw.

### Gameplay (64)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `AI_Nav_Breakout` | AI Nav BreakOut | Marks the time that a Nav clip/state can be interrupted by AI nav |  |
| `AllowLedgeFall_End` | Allow Ledge Fall End |  |  |
| `AllowLedgeFall_Start` | Allow Ledge Fall Start |  | **Allow Fall Over Ledge** (bool): If the collision behavior should occur with the target and not just other unsynced characters.<br>**Apply To Synced Characters** (bool): Synced Characters will inherit this setting and use the timing of this character's event window. |
| `AllowLedgeFall_Window` | Allow Ledge Fall Window |  |  |
| `ApplyChildPropDamage` | ApplyChildPropDamage | Applies Prop Damage to all Linked props | **ImpactLvl** (int): Impact Level<br>**CharacterCount** (int): number of characters that contribute<br>**Animation** (string): Optionally jump to animation if it would have broken. |
| `ApplyPropDamage` | ApplyPropDamage | Apply prop damage but will not break the prop. | **ImpactLvl** (int): Impact Level<br>**CharacterCount** (int): number of characters that contribute<br>**Animation** (string): Optionally jump to animation if it would have broken. |
| `ApronDismount_Window` | Apron Dismount Window | Forces nearby characters to dismount the apron and prevents mounting |  |
| `BranchIntoLedgeFall` | Branch Into Ledge Fall |  | **Descriptor** (stringhash): StateLedgeFall will set this descriptor as a one-shot before playing any animation.<br>**Check POI** (bool): Should Check for POI |
| `BreakForce_Window` | Break Force Window | Character Break Force |  |
| `Breakout` | BreakOut | Marks that a clip/state can be interrupted after this event | **NavOnly** (bool): Clears modal breakout state |
| `DirectionalThrow_End` | DirectionalThrow_End |  |  |
| `DirectionalThrow_Start` | DirectionalThrow_Start |  | **PivotPoint** (enum): The point to rotate around<br>**RotationDirection** (enum): The direction you are allowed to rotate towards<br>**RotationSpeed** (float): The number of degrees you can rotate in a single frame<br>**SteerAs** (enum): This character will end up where you're pointing<br>**EndFrameToUse** (enum): We'll use the rotation of the SteerAs character on this frame to determine our goal |
| `DirectionalThrow_Window` | DirectionalThrow_Window |  |  |
| `DisableApronDismount` | Disable Apron Dismount |  |  |
| `DisableEnvLeanReaction` | Disable Env Lean Reaction | Disable Env Lean Reaction |  |
| `DisableSyncDisplacement` | Disable Sync Displacement |  |  |
| `DodgeBreakoutEnd` | DodgeBreakoutEnd |  |  |
| `DodgeBreakoutStart` | DodgeBreakoutStart |  |  |
| `DodgeBreakoutWindow` | DodgeBreakout_Window |  |  |
| `EarlyRecovery` | EarlyRecovery |  |  |
| `EnableApronDismount` | Enable Apron Dismount |  | **Range** (float): m |
| `EnableEnvLeanReaction` | Enable Env Lean Reaction | Enable Env Lean Reaction |  |
| `EnableSyncDisplacement` | Enable Sync Displacement |  |  |
| `EndBreakForce` | End Break Force |  |  |
| `EndImpactBranch` | End ImpactBranch |  |  |
| `EndPullbackAttack` | End Pullback Attack |  |  |
| `EndStaminaRateModifier` | End Stamina Rate Modifier |  |  |
| `EndState` | End State | Jump to a new state at the end | **State** (stringhash): Next State<br>**Force State Restart** (bool): Force a state change even if the character is already in this state (would then restart the state) |
| `EndSteering` | End Steering |  |  |
| `EnvLeanReaction` | Env Lean Reaction | Allow for transitioning into an environmental lean reaction |  |
| `GrabAttack_End` | GrabAttack_End |  |  |
| `GrabAttack_Start` | GrabAttack_Start |  |  |
| `GrabAttack_Window` | GrabAttack_Window |  |  |
| `GrappleCarryChanceEnd` | GrappleCarryChanceEnd | Clears the Branch Chance Flag and enters a post grapple chance function | **CarryPose** (enum): The Base Pose<br>**CarryMirror** (bool): Mirror carry animation<br>**CarryInterpFrame** (int): TBD |
| `GrappleCarryChanceStart` | GrappleCarryChanceStart | Sets the Branch Chance Flag |  |
| `GrappleCarryChance_Window` | GrappleCarryChance | Define window in anim where the Grapple Carry Chance can occur |  |
| `ImpactBranch_Window` | ImpactBranch Window | Play ImpactReaction is collision occurs within window. |  |
| `InputBufferEnd` | Input Buffer End | Input Buffer End |  |
| `InputBufferStart` | Input Buffer Start | Input Buffer Start |  |
| `InputBufferWindow` | Input Buffer Window | Input Buffer Window |  |
| `JumpPadTakeoff` | Jump Pad Takeoff | Moment that physics takes over for jumpad |  |
| `LadderClimbStaminaCost` | Ladder Climb Stamina Cost | Lose stamina at this point due to climbing a new rung on a ladder | **Climb Speed** (enum): How fast are you going up the ladder |
| `PullbackAttack_Window` | Pullback Attack Window | The window during an irish whip when you can perform a pullback attack |  |
| `ReactionBranch` | ReactionBranch |  | **ReactionGroup** (string): ReactionGroup |
| `SetCorner` | SetCorner | Set what corner the wrestler is currently associated with | **Corner** (int): Corner to associate with character<br>**Corner Near Bone** (stringhash): Locate nearest corner to this bone |
| `SetRunning` | SetRunning | Logic that used to be tied to changing poses to Running, now wrapped up in its own event |  |
| `SetTrenchRingRope` | Set Trench Ring Rope | Sets the ring and rope to the character's relative direction in the trench | **Direction** (enum): Character relative |
| `SlowRecovery` | SlowRecovery |  | **Impact Type** (enum): Impact Type for Recovery Animation |
| `StaminaRateModifier_Window` | Stamina Rate Modifier Window | If the character’s Stamina is at or below the threshold defined in Stamina.jdatatree, then this animation’s playback rate will be modified during the window. |  |
| `StartBreakForce` | Start Break Force |  | **ImpactLvl** (int): Impact Level<br>**CharacterCount** (int): number of characters that contribute |
| `StartComebackMinigame` | StartComebackMinigame | Starts a minigame sequence for a comeback | **Duration** (float): How long the minigame lasts, in seconds |
| `StartImpactBranch` | Start ImpactBranch |  | **ImpactReaction** (string): ImpactReaction |
| `StartOperating` | Start Operating |  |  |
| `StartPullbackAttack` | Start Pullback Attack |  |  |
| `StartStaminaRateModifer` | Start Stamina Rate Modifier |  | **Rate Modifier** (int): Percentage value defining the rate of the animation when Stamina is too low. 100 is unchanged.<br>**Ramp Frames** (int): Playback rate will interpolate to and from the specified Rate Modifier at the beginning and end of the window. This frame setting determines how quickly that occurs. |
| `StartSteering` | Start Steering |  |  |
| `StartTradingBlows` | Start Trading Blows | Starts the trading blows sequence from pins or reversals etc | **Starts From** (enum): What action is starting Trading Blows? |
| `Steering_Window` | Steering Window | Enable Navi System rotation |  |
| `StopOperating` | Stop Operating |  |  |
| `StopOperating_Window` | Stop Operating Window | Used to signal that a character has temporarily lost agency in a situation they otherwise would have agency |  |
| `StrikeReactionBranch` | StrikeReactionBranch |  |  |
| `SyncDisplacementDisable_Window` | Sync Displacement Disable Window | Disable sync displacement |  |
| `SyncOff` | SyncOff | Turn off SyncPos?? | **Remove Self Only** (bool): Remove the object firing the event from the sync only allowing the other objects to remain synced |
| `TrenchSpringboardBranch` | WarGames Springboard Cross-Trench Branch Frame |  |  |

### Global_Lighting (53)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `CancelTransitionLights` | Cancel Transition Lights | Cancel Transition Ring Lighting for the duration of this cutscene - will avoid ring spotlight during the intro |  |
| `CeilingLightPreset` | Ceiling LightPreset | Set Ceiling Light Preset |  |
| `CeilingLightPreset_Start` | CeilingLightPreset_Start | Set Ceiling Light Preset | **Ceiling Light Preset** (int): Ceiling Light Preset ID<br>**Interpolate Frames** (int): Preset interpolation frames |
| `CeilingLightPreset_Stop` | CeilingLightPreset_Stop | Ceiling Light Preset Stop |  |
| `ChangeLightSettings` | ChangeLightSettings | Cutscene.ChangeLightSettings Start : Change between cutscene and in-game lighting |  |
| `ChangeLightSettings_Start` | ChangeLightSettings_Start | Cutscene.ChangeLightSettings Start : Change between cutscene and in-game lighting | **LightType** (enum): Lighting type : 0 = in-game, 1 = cutscene, 2 = in-game with homing<br>**InterpolationFrames** (int): Interpolation Frames |
| `ChangeLightSettings_Stop` | ChangeLightSettings_Stop | Cutscene.ChangeLightSettings Stop |  |
| `CutsceneGILightPreset` | CutsceneGI LightPreset | Set CutsceneGI Light Preset |  |
| `CutsceneGILightPreset_Start` | CutsceneGILightPreset_Start | Set CutsceneGI Light Preset | **CutsceneGI Light Preset** (bool): CutsceneGI Light Preset ID<br>**Interpolate Frames** (int): Preset interpolation frames |
| `CutsceneGILightPreset_Stop` | CutsceneGILightPreset_Stop | CutsceneGI Light Preset Stop |  |
| `EnableLaserLights` | EnableLaserLights | Cutscene.EnableLaserLights : Enable laser lights for specific parts of the arena |  |
| `EnableLaserLights_Start` | EnableLaserLights_Start | Cutscene.EnableLaserLights Start :  Enable laser lights for specific parts of the arena | **Entrance** (bool): Enable Laser Lights for Entrance<br>**Ceiling** (bool): Enable Laser Lights for Ceiling<br>**Stadium** (bool): Enable Laser Lights for Stadium<br>**Searchlight** (bool): Enable Laser Lights for Searchlight |
| `EnableLaserLights_Stop` | EnableLaserLights_Stop | Cutscene.EnableLaserLights Stop |  |
| `EntranceLightPreset` | Entrance LightPreset | Set Entrance Light Preset |  |
| `EntranceLightPreset_Start` | EntranceLightPreset_Start | Set Entrance Light Preset | **Entrance Light Preset** (int): Entrance Light Preset ID<br>**Interpolate Frames** (int): Preset interpolation frames |
| `EntranceLightPreset_Stop` | EntranceLightPreset_Stop | Entrance Light Preset Stop |  |
| `LightMotionByCastIndex` | LightMotionByCastIndex | Cutscene.LightMotionByCastIndex : Change light settings to a cast member's default entrance settings |  |
| `LightMotionByCastIndex_Start` | LightMotionByCastIndex_Start | Cutscene.LightMotionByCastIndex : Change light settings to a cast member's default entrance settings | **CastIndex** (int): Cast Member index to pull light motion from<br>**EntranceOverride** (int): Override default entrance light with this preset (-1 : no override)<br>**CeilingOverride** (int): Override default ceiling light with this preset (-1 : no override)<br>**StadiumOverride** (int): Override default stadium light with this preset (-1 : no override)<br>**SearchlightOverride** (int): Override default searchlight with this preset (-1 : no override)<br>**VideoModelOverride** (int): Override video model (-1 : no override)<br>**InterFramesOverride** (int): Override interpolation frames (-1 : no override)<br>**CutsceneGIOverride** (int): Override cutscene GI (-1 : no override)<br>**UsePostProcess** (bool): Use post process from default entrance<br>**UsePalette** (bool): Use palette from default entrance |
| `LightMotionByCastIndex_Stop` | LightMotionByCastIndex_Stop | Cutscene.LightMotionByCastIndex Stop |  |
| `LightMotionByRosterID` | LightMotionByRosterID | Cutscene.LightMotionByRosterID : Change light settings to a roster ID's default entrance settings |  |
| `LightMotionByRosterID_Start` | LightMotionByRosterID_Start | Cutscene.LightMotionByRosterID : Change light settings to a roster ID's default entrance settings | **RosterID** (int): Roster ID to pull light motion from<br>**EntranceOverride** (int): Override default entrance light with this preset (-1 : no override)<br>**CeilingOverride** (int): Override default ceiling light with this preset (-1 : no override)<br>**StadiumOverride** (int): Override default stadium light with this preset (-1 : no override)<br>**SearchlightOverride** (int): Override default searchlight with this preset (-1 : no override)<br>**VideoModelOverride** (int): Override video model (-1 : no override)<br>**InterFramesOverride** (int): Override interpolation frames (-1 : no override)<br>**CutsceneGIOverride** (int): Override cutscene GI (-1 : no override)<br>**UsePostProcess** (bool): Use post process from default entrance<br>**UsePalette** (bool): Use palette from default entrance |
| `LightMotionByRosterID_Stop` | LightMotionByRosterID_Stop | Cutscene.LightMotionByRosterID Stop |  |
| `LightPreset` | LightPreset | Cutscene.LightPreset : change light preset |  |
| `LightPreset_Start` | LightPreset_Start | Cutscene.LightPreset Start : Set all Light Preset parameters | **Entrance Light Preset** (int): Entrance Light Preset ID<br>**Ceiling Light Preset** (int): Ceiling Light Preset ID<br>**Stadium Light Preset** (int): Stadium Light Preset ID<br>**SearchLight Preset** (int): SearchLight Light Preset ID<br>**Use Video Model** (bool): Use Effective Video Model<br>**Interpolate Frames** (int): Preset interpolation frames<br>**Cutscene GI** (bool): Use Cutscene GI |
| `LightPreset_Stop` | LightPreset_Stop | Cutscene.LightPreset Stop |  |
| `SearchlightLightPreset` | Searchlight LightPreset | Set Searchlight Light Preset |  |
| `SearchlightLightPreset_Start` | SearchlightLightPreset_Start | Set Searchlight Light Preset | **Searchlight Light Preset** (int): Searchlight Light Preset ID<br>**Interpolate Frames** (int): Preset interpolation frames |
| `SearchlightLightPreset_Stop` | SearchlightLightPreset_Stop | Searchlight Light Preset Stop |  |
| `SelfShadowLightSource` | SelfShadowLightSource | Cutscene.SelfShadowLightSource : Change light palette to a roster ID's |  |
| `SelfShadowLightSource_Start` | SelfShadowLightSource_Start | Cutscene.SelfShadowLightSource Start : Change light palette to a roster ID's | **UseSelfShadow** (int): Use self shadow. 0=No, 1=Yes |
| `SelfShadowLightSource_Stop` | SelfShadowLightSource_Stop | Cutscene.SelfShadowLightSource Stop |  |
| `SetLightshowPalette` | SetLightshowPalette | Cutscene.SetLightshowPalette : Change light palette to arbitrary colors |  |
| `SetLightshowPalette_Start` | SetLightshowPalette_Start | Cutscene.SetLightshowPalette : Change light palette to arbitrary colors | **Color0_R** (int): Color 0 Red<br>**Color0_G** (int): Color 0 Green<br>**Color0_B** (int): Color 0 Blue<br>**Color1_R** (int): Color 1 Red<br>**Color1_G** (int): Color 1 Green<br>**Color1_B** (int): Color 1 Blue<br>**Color2_R** (int): Color 2 Red<br>**Color2_G** (int): Color 2 Green<br>**Color2_B** (int): Color 2 Blue<br>**Color3_R** (int): Color 3 Red<br>**Color3_G** (int): Color 3 Green<br>**Color3_B** (int): Color 3 Blue<br>**Color4_R** (int): Color 4 Red<br>**Color4_G** (int): Color 4 Green<br>**Color4_B** (int): Color 4 Blue<br>**Color5_R** (int): Color 5 Red<br>**Color5_G** (int): Color 5 Green<br>**Color5_B** (int): Color 5 Blue |
| `SetLightshowPalette_Stop` | SetLightshowPalette_Stop | Cutscene.SetLightshowPalette Stop |  |
| `SetRosterPalette` | SetRosterPalette | Cutscene.SetRosterPalette : Change light palette to a roster ID's |  |
| `SetRosterPaletteByCastIndex` | SetRosterPaletteByCastIndex | Cutscene.SetRosterPaletteByCastIndex : Change light palette to a roster ID's |  |
| `SetRosterPaletteByCastIndex_Start` | SetRosterPaletteByCastIndex_Start | Cutscene.SetRosterPaletteByCastIndex Start : Change light palette to a CastIndex palette | **CastIndex** (int): CastIndex to pull palette from |
| `SetRosterPaletteByCastIndex_Stop` | SetRosterPaletteByCastIndex_Stop | Cutscene.SetRosterPaletteByCastIndex Stop |  |
| `SetRosterPalette_Start` | SetRosterPalette_Start | Cutscene.SetRosterPalette Start : Change light palette to a roster ID's | **RosterID** (int): Roster ID to pull palette from |
| `SetRosterPalette_Stop` | SetRosterPalette_Stop | Cutscene.SetRosterPalette Stop |  |
| `SetSearchlight` | Set Searchlight | Override Single Spotlight Parameters | **Searchlight ID** (enum): Searchlight to override<br>**Set Main Light** (bool): Set Main Searchlight Color (with light shaft)<br>**Set Sub Light** (bool): Set Sub Searchlight Color (without light shaft, only halo color)<br>**Target Char Index** (int): Motion Cast to target with searchlight (0,1,2,3)<br>**Intensity** (float): Light Intensity<br>**Color R** (float): Light Color R<br>**Color G** (float): Light Color G<br>**Color B** (float): Light Color B |
| `SetupSSLight` | SetupSSLight | Cutscene.SetupSSLight : Change light diffuse/specular parameters. |  |
| `SetupSSLight_Start` | SetupSSLight_Start | Cutscene.SetupSSLight Start : Change light diffuse/specular parameters | **DiffuseMultiplier** (int): Diffuse Multiplier<br>**SpecularMultiplier** (int): Specular Multiplier |
| `SetupSSLight_Stop` | SetupSSLight_Stop | Cutscene.SetupSSLight Stop |  |
| `SpotLightMask` | SpotLightMask | Cutscene.SpotLightMask : Change spotlight mask rate |  |
| `SpotLightMask_Start` | SpotLightMask_Start | Cutscene.SpotLightMask Start : Change spotlight mask rate | **Enable** (int): Enable spotlight mask (deprecated)<br>**TextureNumber** (int): Mask texture ID<br>**FadeFrames** (int): Duration of the fade in frames |
| `SpotLightMask_Stop` | SpotLightMask_Stop | Cutscene.SpotLightMask Stop |  |
| `StadiumLightPreset` | Stadium LightPreset | Set Stadium Light Preset |  |
| `StadiumLightPreset_Start` | StadiumLightPreset_Start | Set Stadium Light Preset | **Stadium Light Preset** (int): Stadium Light Preset ID<br>**Interpolate Frames** (int): Preset interpolation frames |
| `StadiumLightPreset_Stop` | StadiumLightPreset_Stop | Stadium Light Preset Stop |  |
| `VideoModelLightPreset` | VideoModel LightPreset | Set VideoModel for Light Preset |  |
| `VideoModelLightPreset_Start` | VideoModelLightPreset_Start | Set VideoModel Light Preset | **VideoModel Light Preset** (bool): Use Video Model<br>**Interpolate Frames** (int): Preset interpolation frames |
| `VideoModelLightPreset_Stop` | VideoModelLightPreset_Stop | Searchlight Light Preset Stop |  |

### Camera (48)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `ActionCameraDamage` | Action Camera Damage | Triggers camera exposure based on player damage | **Exposure Intensity** (float): The intensity of the camera exposure<br>**Duration** (float): Number of frames to play the exposure |
| `ActionCameraNoise` | Action Camera Noise | Triggers a camera noise effect for a period of time | **Type** (enum): The type of noise<br>**Duration** (int): Number of frames to play the noise<br>**Intensity** (enum): The intensity of the noise |
| `ActionCameraZoom` | Action Camera Zoom | Triggers a camera zoom effect | **Start view angle source** (enum): Where the starting value for the zoom comes from<br>**Current** (): Uses the actual view angle that is currently live<br>**Camera** (): Uses the original view angle passed to the camera<br>**Fixed start view angle** (float): Initial view angle of the zoom if the source is 'Fixed'<br>**End view angle source** (enum): Where the ending value for the zoom comes from<br>**Current** (): Uses the actual view angle that is currently live<br>**Camera** (): Uses the original view angle passed to the camera<br>**Fixed end view angle** (float): Final view angle of the zoom if the source is 'Fixed'<br>**Zoom Delay** (float): The number of frames to wait before starting the zoom<br>**Zoom Duration** (float): The length of the zoom in frames<br>**Zoom Easing** (enum): What kind of easing to use to transition between the initial and final view angles |
| `AnimatedAdjust_Window` | Animated Height Adjustment Window | Define a window where the animated camera will adjust for character height |  |
| `AnimatedCameraEnd` | Animated Camera End | The end of an animated camera |  |
| `AnimatedCameraHeightAdjust` | Animated Cam Height Adjust | Marks the beginning of when the animated camera should adjust for the height of characters | **Camera bone** (enum): Which animated camera bone this event applies to<br>**Cast** (enum): Who to include when calculating the adjustment<br>**Blend frames** (int): Number of frames over which to blend to the adjusted height<br>**Move type** (enum): How the camera moves to adjust for the character heights<br>**Target bone** (enum): The place on the character that will influence the height adjustment |
| `AnimatedCameraHeightAdjustOff` | Animated Cam Height Adjust Off | Marks the end of height adjustment | **Blend frames** (int): Number of frames over which to blend from the adjusted height |
| `AnimatedCameraStart` | Animated Camera Start | The start of an animated camera | **Blend transition** (bool): Whether or not the animated camera should use blended animation data<br>**Force camera** (enum): The logic about whether to force a specific camera or allow obstruction tests to determine the chosen camera |
| `AnimatedCamera_Window` | Animated Camera Window | Define a window during which the camera will follow bone animation |  |
| `CAMSLOPE` | Camera on Slope (CamSlope) | Camera is on ramp slope | **On Slope** (int): Camera is on slope |
| `CamAdjust` | Cam Adjust | Procedural camera adjustment to preserve target framing | **Adjust Style** (enum)<br>**Cast A** (stringhash): First target role (required)<br>**Cast B** (stringhash): Second target role (optional)<br>**Blend Frames** (int): Blend-in frames (60fps)<br>**Target** (stringhash): Framing target |
| `CamAdjustOff` | Cam Adjust Off | Turn off Cam Adjust | **Blend Frames** (int): Blend-out frames (60fps) |
| `CameraVibrate` | Camera Vibration | Camera Vibration | **Vibrate Power** (enum): Vibration Power |
| `ChangeCamObj` | Change Camera Object | Change camera type | **Type** (int): Camera type |
| `ChangeCamObjDOF` | Change Camera Object (inc DOF) | Change camera type | **Type** (int): Camera type<br>**Cast Number** (int): Character cast number<br>**Distance** (float): Distance in meters<br>**Near** (int): Amount of foreground blur (1-100)<br>**Far** (int): Amount of background blur (1-100)<br>**Blend Frames** (int): Number of fade-in frames |
| `DOF` | Depth of Field | Control depth of field | **Cast Number** (int): Character cast number<br>**Distance** (float): Distance in meters<br>**Near** (int): Amount of foreground blur (1-100)<br>**Far** (int): Amount of background blur (1-100)<br>**Blend Frames** (int): Number of fade-in frames |
| `DOF2` | Depth of Field (2K26) | Control depth of field | **Cast Number** (int): Character cast number<br>**Focal Distance** (float): Focal Distance<br>**F-value** (float): F-Value<br>**Blend Frames** (int): Number of fade-in frames |
| `DOF2_Blacklist` | Depth of Field Blacklist (2K26) | Control depth of field exclusion | **Cast Number1** (int): Character cast number1<br>**Cast Number2** (int): Character cast number2<br>**Cast Number3** (int): Character cast number3<br>**Cast Number4** (int): Character cast number4<br>**F-value** (float): F-Value<br>**Blend Frames** (int): Number of fade-in frames |
| `DOF2_Whitelist` | Depth of Field Whitelist (2K26) | Control depth of field inclusion | **Cast Number1** (int): Character cast number1<br>**Cast Number2** (int): Character cast number2<br>**Cast Number3** (int): Character cast number3<br>**Cast Number4** (int): Character cast number4<br>**F-value** (float): F-Value<br>**Blend Frames** (int): Number of fade-in frames |
| `DisableUserCamera` | Disable User Camera | Disable User Camera |  |
| `DisableUserCamera_Start` | Disable User Camera Start | Start Disable User Camera |  |
| `DisableUserCamera_Stop` | Disable User Camera Stop | Stop Disable User Camera |  |
| `EnableProceduralCamera` | Enable Procedural Camera | Enable Procedural Camera |  |
| `EnableProceduralCamera_Start` | Enable Procedural Camera Start | Start Enable Procedural Camera |  |
| `EnableProceduralCamera_Stop` | Enable Procedural Camera Stop | Stop Enable Procedural Camera |  |
| `InterpolateCamera` | Request Camera Interpolation | Requests camera system interpolation | **Duration (Frames)** (int): Length of the interpolation, in frames |
| `LookAtTronOFF` | LookAt Tron OFF | Turn look at TRON OFF | **Blend Frames** (int): Number of fade-in frames |
| `LookAtTronON` | LookAt Tron ON | Turn look at TRON ON | **Blend Frames** (int): Number of fade-in frames |
| `PresentationCameraEnd` | Action Camera End | End of a procedural camera window | **Transition Frames** (int): Number of frames to blend to default position, 0 for a Cut |
| `PresentationCameraStart` | Action Camera Start | Define window for procedural cameras |  |
| `PresentationCamera_Window` | Action Camera Window | Define camera settings for a procedural camera shot |  |
| `PresentationCut` | ActionCam Cut | Define camera settings for a procedural shot | **Shot Type** (enum): Type of camera shot<br>**Target** (enum): Target character<br>**View** (enum): How we are viewing the target<br>**Shoulder Cam Ramp Side** ()<br>**Shoulder Cam Far Side** ()<br>**Shoulder Cam Announce Table Side** ()<br>**Shoulder Cam Side Closest to Target** ()<br>**Hard Cam** ()<br>**TargetBone** (enum): What part of the target to look at<br>**Elevation** (enum): Camera height relative to target<br>**Movement** (enum): How the camera moves<br>**Targeting** (enum): How the camera updates what it's looking at<br>**Target Smoothing** (float): Smoothing factor for the target's position. 0.0 to 1.0, where 0.0 is no smoothing.<br>**Style** (enum): Style of camera to use<br>**Initial view angle** (float): The view angle of the camera<br>**Initial view angle source** (enum): Where the initial view angle for the zoom comes from<br>**Current** (): Uses the view angle that was active before this Presentation Cut<br>**Final view angle source** (enum): Where the final view angle for the zoom comes from<br>**Current** (): Uses the view angle that was active before this Presentation Cut<br>**Normal** (): Uses normal view angle associated with this cut, i.e., the 'Initial view angle'<br>**Final view angle** (float): A fixed view angle for the zoom to end at<br>**Zoom Delay** (float): The number of frames to wait before starting the zoom<br>**Zoom Duration** (float): The length of the zoom in frames<br>**Zoom Easing** (enum): What kind of easing to use to transition between the initial and final view angles<br>**DOF** (string): Depth Of Field preset to use<br>**No Bokeh zone** (enum): A designated area that will have no bokeh affect applied<br>**Transition Frames** (int): Number of frames to move to new position, 0 for a Cut<br>**Continue Shot** (bool): Continue the previous camera type with a new target<br>**Ignore bone rotation** (bool): Camera will ignore rotaton of the target bone, instead basing placement on the rotation of the root bone<br>**Ignore shot boundaries** (bool): Camera cut will ignore the gameplay shot before this cut when adjusting the placement of the camera for this shot<br>**Skip obstruction check** (bool): Don't check for or try to avoid obstructions when placing the camera for this shot.<br>**Allow fallback shot** (bool): If the intended shot fails, whether to attempt a generic fallback shot or just give up. |
| `Replay` | Replay Window | Configures replay cameras, timing and transitions |  |
| `ReplayWindowEnd` | Replay Window End |  |  |
| `ReplayWindowStart` | Replay Window Start |  | **WaitFrames** (int): How many Frames it should wait before starting the replay<br>**Transition1** (enum): Transition used before Replay 1<br>**Camera1** (int): Spectator lens camera number for Replay 1<br>**StartFrame1** (int): Time offset to start Replay 1<br>**EndFrame1** (int): Time offset to end Replay 1<br>**Transition2** (enum): Transition used after Replay 1<br>**Camera2** (int): Spectator lens camera number for Replay 2<br>**StartFrame2** (int): Time offset to start Replay 2<br>**EndFrame2** (int): Time offset to end Replay 2<br>**Transition3** (enum): Transition used after Replay 2<br>**Camera3** (int): Spectator lens camera number for Replay 3<br>**StartFrame3** (int): Time offset to start Replay 3<br>**EndFrame3** (int): Time offset to end Replay 3<br>**Transition4** (enum): Transition used after Replay 3 |
| `SIGNOFF` | Hide Sign (SignOff) | Hide Sign | **Sign number** (int): Number of sign to hide (max: 6) |
| `SIGNON` | Show Sign (SignOn) | Show Sign | **Sign number** (int): Number of sign to show (max: 6) |
| `SetFocusGameCam` | Set focus for game camera | Set the focus for the game camera | **Cast Number** (int): Cast number<br>**Target** (int): Set whether is targeted or not |
| `SetH3` | SetH3 | Aligns camera position or angle to average height of cast members 2-6 | **Cast Number** (int): Character cast number<br>**Blend Frames** (int): Number of fade-in frames<br>**Move type** (enum): Type of camera move<br>**Target** (enum): Look at target |
| `SetHOff` | SetHOff | Transition to non-height adjusted camera | **Blend Frames** (int): Number of fade-in frames |
| `SetPlaybackRate_End` | Set Playback Rate End | Playback rate adjustment end (cutscene only) | **Blend Frames** (int): Number of frames to blend out effect |
| `SetPlaybackRate_Start` | Set Playback Rate Start | Playback rate adjustment start (cutscene only) | **Playback Rate** (float): Desired playback rate<br>**Blend Frames** (int): Number of frames to blend in effect |
| `SetPlaybackRate_Window` | Set Playback Rate Window | Adjust playback rate (cutscene only) |  |
| `Wseth2` | Wseth2 | Aligns camera position to average height of A and B | **Cast A Number** (int): Character A cast number<br>**Cast B Number** (int): Character B cast number<br>**Blend Frames** (int): Number of fade-in frames |
| `WsethRot2` | WsethRot2 | Aligns camera angle to average height of A and B | **Cast A Number** (int): Character A cast number<br>**Cast B Number** (int): Character B cast number<br>**Blend Frames** (int): Number of fade-in frames |
| `nameplate` | Display Nameplate | Show or Hide nameplate | **Display** (int): Show or Hide |
| `seth2` | seth2 | Aligns camera position to height of CAST_A | **Cast Number** (int): Character cast number<br>**Blend Frames** (int): Number of fade-in frames |
| `sethRot2` | sethRot2 | Aligns camera angle to height of CAST_A | **Cast Number** (int): Character cast number<br>**Blend Frames** (int): Number of fade-in frames |

### Cutscene (35)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `AlignToSlope_End` | Align to Slope End | Correct x-orientation according to ramp slope | **Rotation Rate** (float): Degrees per frame of allowed rotation (60fps)<br>**Offset Z** (float): Offset from root z for slope detection |
| `AlignToSlope_Start` | Align to Slope Start | Correct x-orientation according to ramp slope | **Rotation Rate** (float): Degrees per frame of allowed rotation (60fps)<br>**Offset Z** (float): Offset from root z for slope detection |
| `AlignToSlope_Window` | Align to Slope Window | Window to snap position and x-orientation to ground height and angle |  |
| `Base` | Base (character height) | Set character skeleton | **Model Type** (enum): Model Type<br>**Height in CM** (float): Character height in CM<br>**AutoGen** (bool): DO NOT EDIT! |
| `BeltType` | Belt Type | Temporary support for authored belt skeleton specification | **Skeleton** (stringhash): ID of the belt this animation was authored on. 2009 assumed if event not set. |
| `BipType` | Character class (BipType) | Set character class for scale and IK | **Model Type** (enum): Model Type |
| `BreakRingForCutscene` | Break Ring For Cutscene |  |  |
| `CrowdFocus` | Crowd Focus | Begins crowd turning to look at this cast character |  |
| `CrowdReaction` | CrowdReaction | Begins a Crowd Reaction | **Reaction** (string): Behavior Tree CrowdAI subtree name to trigger<br>**ReactionLevel** (float): Reaction Level controls percentage of crowd participating |
| `EYEEVENT` | EyeEvent | Align eyes to specified cast | **Cast Number** (int): Character cast number, 255 to turn off |
| `EYEEVENT2` | EyeEvent2 | Align other character's eyes to specified camera | **Cast Number** (int): Character cast number<br>**Camera** (int): Camera number, 255 to turn off |
| `GoToGame` | GoToGame | Set options for the character when transitioning back to the game. | **Animation State** (stringhash): Animation State name<br>**Style** (stringhash): Animation Style<br>**Mirror** (bool) |
| `GotoEnd` | GotoEnd | Force cutscene to end based on random probability | **Percentage (0-100)** (int): Probabilty % |
| `HIACBreakTopCell` | HIAC Break Top Cell |  | **Cell ID** (int): Top Cell to break, 0-3 |
| `HIACMatchCageOff` | HIACMatchCageOff |  |  |
| `HIACMatchCageOn` | HIACMatchCageOn |  |  |
| `HIACMatchCellOff` | HIACMatchCellOff |  |  |
| `HIACMatchCellOn` | HIACMatchCellOn |  |  |
| `HideWeaponByID` | Hide Weapon By Number | Hide all weapons with matching Prop Model No | **Prop Model No** (int): Prop model no to hide |
| `LOOKOFF` | Look Off | Adjust head to look at opponent's height | **Blend Frames** (int): Number of fade-in frames |
| `LOOKON` | Look On | Adjust head to look at opponent's height | **Blend Frames** (int): Number of fade-in frames |
| `LOOKONCAST` | Look On Cast | Adjust head to look at opponent's height | **Cast Number** (int): Character cast number<br>**Blend Frames** (int): Number of fade-in frames |
| `ResetPhysics` | Reset Physics | Reset physics state of cloth and hair (?) |  |
| `ResetStairs` | Reset Stairs | Reset stairs | **Left** (bool): Rebuild left stairs<br>**Right** (bool): Rebuild right stairs |
| `RtcsWeaponDispOFF` | RtcsWeaponDispOFF | Hide weapon hide 0: Near the live party's seat 1: Screen front 2: Flower side 3: Screen back 4: Iron staircase out | **Area** (enum): 0: RS - AnncTable 1: RS - Hardcam 2: RS - Ramp Side 3: RS - Backside 4: Unused 5: Ring 6: Prize Above Ring |
| `RtcsWeaponDispON` | RtcsWeaponDispON | put out hidden weapons | **Area** (enum): 0: RS - AnncTable 1: RS - Hardcam 2: RS - Ramp Side 3: RS - Backside 4: Unused 5: Ring 6: Prize Above Ring |
| `SetAI` | SetAI | SetAI character state | **Cast Number** (int): Cast Number<br>**AI Mode (Kenri)** (enum): Character AI Mode<br>**KENRI_NON** ()<br>**REF** ()<br>**RANNYU** ()<br>**JYAMA** ()<br>**RUMBLE_LOSE** ()<br>**KENRI_MANAGER** ()<br>**LEFT** ()<br>**TURNBACK** ()<br>**KENRI_SWOGGLE** () |
| `SetHavokOff` | Turn Havok Off | Turn Havok Off | **CastNumber** (int): Number of cast member |
| `SetHavokOn` | Turn Havok On | Turn Havok On | **CastNumber** (int): Number of cast member<br>**Part** (int): Body Part<br>**Include Weapons** (bool): Should body part collide with weapons |
| `SyncSlopeCorrection_End` | Sync Slope Correction End | Synchronize slope correction to another cast's position |  |
| `SyncSlopeCorrection_Start` | Sync Slope Correction Start | Synchronize slope correction to another cast's position | **Cast** (int): CastNo to sync to |
| `SyncSlopeCorrection_Window` | Sync Slope Correction Window | Synchronize slope correction to another cast's position |  |
| `Vol_Rope_Off` | Stop volumetric rope | Deactivate volumetric rope | **Dummy** (int): UNKNOWN |
| `Vol_Rope_On` | Start volumetric rope | Activate volumetric rope | **Dummy** (int): UNKNOWN<br>**Target rope direction** (enum): side of ring<br>**Target rope height** (enum): Height of rope |
| `XBase` | XBase (character height) | Automatic Event Continuity | **Model Type** (enum): Model Type<br>**Height in CM** (float): Character height in CM<br>**AutoGen** (bool): DO NOT EDIT! |

### Props (32)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `AttachPropTo` | Attach Prop To | Attach this prop to a character bone | **Bone** (string): Character attach bone<br>**Target Character** (enum): Attach target |
| `ChangePropState` | Change Prop State | Change state of prop | **State** (stringhash): State to change to<br>**Force Change** (bool): Force a change even if the prop is already in this state (would then restart the state) |
| `DisablePropGrip_Window` | Disable Prop Grip | Turn off the Prop Grip temporarily. |  |
| `LadderHolderFollowBelt` | Set Ladder Holder Follow Belt | Make the belt ignore the position of the holder except the current one |  |
| `PropContactBreak` | Prop Contact Break | Break the prop on contact |  |
| `PropContactBreakEnd` | Prop Contact Break End | Prop Contact Break End |  |
| `PropContactBreakStart` | Prop Contact Break Start | Prop Contact Break Start |  |
| `PropDisappear` | Prop Disappear | Fade out and destroy prop | **Fade Out Frames** (int): Number of fade frames (60fps) |
| `PropDrop` | Prop Drop | Drop previously attached prop | **Prop Name** (string): Name (Tag) of the prop to be detached.<br>**Category** (string): Prop category to drop.<br>**Hand** (enum): Which hand to drop the prop from.<br>**Style** (enum): Prop drop style<br>**Unlock prop** (bool): Unlocks prop on drop, if true<br>**(Style:Release only)Release prop to physics** (bool): Release the prop to free physics. Effective when style is Release |
| `PropEndState` | Prop End State | Jump to a new state at the end | **State** (stringhash): Next State<br>**Force State Restart** (bool): Force a state change even if the character is already in this state (would then restart the state) |
| `PropSelfBreak` | Prop Self Break |  |  |
| `PropSpawn` | Orion Prop Spawn |  |  |
| `PropSpawnEnd` | Orion Prop Spawn End | Turns Orion prop back to thin air | **Delay** (float): Delay before destroying the prop |
| `PropSpawnStart` | Orion Prop Spawn Start | Creates a prop in Orion out of thin air | **Type Name** (string)<br>**Prop Name** (string): Name (Tag) of the prop to be attached.<br>**Attach** (string)<br>**Prop Anim** (string) |
| `PropTake` | Prop Take | Take prop and attach to hands, mouth, ... | **Prop Name** (stringhash): Name (Tag) of the prop to be attached.<br>**Prop Category** (stringhash): Category of the prop to be attached<br>**Bone** (string): Place where the item will be attached.<br>**Attach Bone Scale Param** (float): applies an offset to the position we are attaching to, ranging from char scale (0.0 : char scaled position) to std scale (1.0 : unscaled position)<br>**Base Bone Scale Param XZ** (float): How much of the character's scale should be applied to the prop base bone animation in XZ (0.0: full char scale) to (1.0: not effected by char scale)<br>**Base Bone Scale Param Y** (float): How much of the character's scale should be applied to the prop base bone animation in Y (0.0: full char scale) to (1.0: not effected by char scale)<br>**Blend Frames** (int): how many frames to blend into the attach scale settings and prop world position.<br>**Use Grip Overlay** (bool): Turn on a hand grip overlay for the prop type.<br>**Take Nearest Prop** (bool): Search for the nearest prop object with PropName. |
| `PropThrowReversal` | Prop Throw Reversal | Prop Throw Attack Reversal |  |
| `PropThrowReversalEnd` | Prop Throw Reversal End | Prop Throw Reversal End |  |
| `PropThrowReversalStart` | Prop Throw Reversal Start | Prop Throw Reversal Start |  |
| `ReleaseToPhysics` | Release To Physics | Release prop from animation to physics |  |
| `SetFire` | Set Fire | Set fire flag on Prop |  |
| `SetInsideAmbulance` | Set Inside Ambulance | Set flag on character to signal if inside ambulance or not | **Is Inside** (bool): Set flag on character to signal if inside ambulance or not |
| `SpawnThumbtacks` | Spawn Thumbtacks | Spawns thumbtacks |  |
| `SpawnThumbtacksCS` | Spawn ThumbtacksCS | Spawns thumbtacksCS |  |
| `SpawnThumbtacksEnd` | Spawn Thumbtacks End |  |  |
| `SpawnThumbtacksEndCS` | Spawn Thumbtacks EndCS |  |  |
| `SpawnThumbtacksStart` | Spawn Thumbtacks Start | Spawns thumbtacks for the duration of this key | **Tacks/second** (int): How many tacks are spawned per second<br>**Spawn bone** (string): What bone to spawn from (will use root if none specificed)<br>**Spawn offset X** (float): Optional X offset (relative to the spawn bone transform)<br>**Spawn offset Y** (float): Optional Y offset (relative to the spawn bone transform)<br>**Spawn offset Z** (float): Optional Z offset (relative to the spawn bone transform)<br>**Spawn emit force** (float): How much force is applied to the emit<br>**Spawn area size** (float): How big should the area that tacks accumulate within be<br>**Spawn area offset** (float): How far offset from the character's feet the center of the area the tacks will aim for is |
| `SpawnThumbtacksStartCS` | Spawn Thumbtacks StartCS | Spawns thumbtacks for the duration of this key | **Tacks/second** (int): How many tacks are spawned per second<br>**Spawn bone** (string): What bone to spawn from (will use root if none specificed)<br>**Spawn offset X** (float): Optional X offset (relative to the spawn bone transform)<br>**Spawn offset Y** (float): Optional Y offset (relative to the spawn bone transform)<br>**Spawn offset Z** (float): Optional Z offset (relative to the spawn bone transform)<br>**Spawn emit force** (float): How much force is applied to the emit<br>**Spawn area size** (float): How big should the area that tacks accumulate within be<br>**Spawn area offset** (float): How far offset from the character's feet the center of the area the tacks will aim for is |
| `StartPropGrip` | Start Prop Grip | Start grip animation | **Prop Name** (string): Name of the prop with grip animation |
| `StopPropGrip` | Stop Prop Grip | Stop grip animation | **Prop Name** (string): Name of the prop with grip animation |
| `WeaponSubState` | Weapon Sub State | Change sub state of weapon |  |
| `WeaponSubStateEnd` | Weapon Sub State End |  |  |
| `WeaponSubStateStart` | Weapon Sub State Start | Change sub state of weapon | **Sub State** (stringhash): Substate Prop Is In |

### Display (31)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `BITOFF` | Hide actor (BitOff) | Hide animated character or object | **Bit** (int): Leave set to 4 |
| `BITON` | Show actor (BitOn) | Show animated character or object | **Bit** (int): Leave set to 4 |
| `DispBG` | Display Background | Show or Hide background elements | **Model number** (int): UNKNOWN<br>**Display Model 1** (int): UNKNOWN<br>**Display Model 2** (int): UNKNOWN<br>**Model number 2** (int): UNKNOWN |
| `DispCommentator` | Display Commentator | Show or Hide Commentator | **Commentator #** (int): Commentator<br>**Display** (int): Show or Hide |
| `DispCommentatorTable` | Display Commentator Table | Show or Hide Commentator Table | **Commentator Table #** (int): Commentator Table<br>**Display** (int): Show or Hide |
| `DispRingApron` | Display Ring Apron | Show or Hide ring apron sides | **Front Apron** (int): Display Front Apron (Commentator Seat Vantage)<br>**Left Apron** (int): Display Left Apron (Commentator Seat Vantage)<br>**Back Apron** (int): Display Back Apron (Commentator Seat Vantage)<br>**Right Apron** (int): Display Right Apron (Commentator Seat Vantage) |
| `DispStair` | Display Stair | Show or Hide steps | **Stair #** (int): Stairs<br>**Display** (int): Show or Hide |
| `DispStairExtended` | Display Stair Extended | Show or Hide steps | **Stair #** (int): Stairs<br>**Type** (int): Stair Type<br>**Display** (int): Show or Hide |
| `DispTCover` | Display Turnbuckle Cover | Show or Hide turnbuckle cover | **Turnbuckle** (int): Turnbuckle<br>**Rope** (int): Rope position<br>**Display** (int): Show or Hide |
| `DispTimekeeper` | Display Timekeeper | Show or Hide Time Keeper and Ring Announcer | **Display** (int): Show or Hide |
| `HideRingMat` | HideRingMat | Hide ring mat |  |
| `OBJBITOFF` | Hide object (ObjBitOff) | Hide animated object unless on specific wrestlers | **Owner Cast ID** (int): Owner's cast<br>**Roster ID** (int): Roster ID (-2 for any)<br>**Costume ID** (stringhash32i): Costume ID (UNASSIGNED for any) |
| `OBJBITOFF_Submodel` | Hide object (ObjBitOff_Submodel) | Hide animated object unless on wrestlers with a specific Submodel | **Owner Cast ID** (int): Owner's cast<br>**Submodel Def #** (int): Submodel ID |
| `OBJBITOFF_SubmodelExt` | Hide object (ObjBitOff_SubmodelExt) | Hide animated object for wrestler with any of the specific Submodels | **Owner Cast ID** (int): Owner's cast<br>**Submodel Def # 1** (int): Submodel ID 1<br>**Submodel Def # 2** (int): Submodel ID 2<br>**Submodel Def # 3** (int): Submodel ID 3<br>**Submodel Def # 4** (int): Submodel ID 4 |
| `OBJBITON` | Show object (ObjBitOn) | Show animated object for specific wrestler | **Owner Cast ID** (int): Owner's cast<br>**Roster ID** (int): Roster ID (-2 for any)<br>**Costume ID** (stringhash32i): Costume ID (UNASSIGNED for any) |
| `OBJBITONEXT` | Show object (ObjBitOnExt) | Show animated object for specific wrestlers | **Owner Cast ID** (int): Owner's cast<br>**Roster ID1** (int): Roster ID (-2 for any)<br>**Costume ID1** (stringhash32i): Costume ID (UNASSIGNED for any)<br>**Roster ID2** (int): Roster ID (-2 for any)<br>**Costume ID2** (stringhash32i): Costume ID (UNASSIGNED for any)<br>**Roster ID3** (int): Roster ID (-2 for any)<br>**Costume ID3** (stringhash32i): Costume ID (UNASSIGNED for any)<br>**Roster ID4** (int): Roster ID (-2 for any)<br>**Costume ID4** (stringhash32i): Costume ID (UNASSIGNED for any) |
| `OBJBITON_Submodel` | Show object (ObjBitOn_Submodel) | Show animated object for wrestler that has a specific Submodel | **Owner Cast ID** (int): Owner's cast<br>**Submodel Def #** (int): Submodel ID |
| `OBJBITON_SubmodelExt` | Show object (ObjBitOn_SubmodelExt) | Show animated object for wrestler with any of the specific Submodels | **Owner Cast ID** (int): Owner's cast<br>**Submodel Def # 1** (int): Submodel ID 1<br>**Submodel Def # 2** (int): Submodel ID 2<br>**Submodel Def # 3** (int): Submodel ID 3<br>**Submodel Def # 4** (int): Submodel ID 4 |
| `RESETSUBMODELDISP` | Reset Sub Model Display | Reset default submodel visibility |  |
| `RESETSUBMODELDISPEXCEPT` | Reset Sub Model Display with Exceptions | Reset default submodel visibility unless any of the following Submodel IDs are present | **Submodel No #1** (int): Submodel No<br>**Submodel No #2** (int): Submodel No<br>**Submodel No #3** (int): Submodel No<br>**Submodel No #4** (int): Submodel No<br>**Submodel No #5** (int): Submodel No<br>**Submodel No #6** (int): Submodel No<br>**Submodel No #7** (int): Submodel No<br>**Submodel No #8** (int): Submodel No |
| `RESETSUBMODELDISPFLAG` | Reset Sub Model Display With Flag | Reset default submodel visibility ONLY IF the ResetSubmodel flag is set to true - using 'Set ResetSubmodel Flag' in the original cutscenes |  |
| `SUBMODELDISP` | Sub Model Display | Show/hide submodel | **Submodel Def #** (int): Submodel ID<br>**Display** (enum): Show or hide the submodel |
| `SUBMODELDISPCOND` | Sub Model Display (Conditional) | Show/hide submodel ONLY IF another SubModel Key is present or absent on the character | **Submodel Def #** (int): Submodel ID to show/hide<br>**Display** (enum): Show or hide the submodel<br>**Required SMK #** (int): Submodel ID required to allow Sub Model Display<br>**Condition** (enum): Check for Presence or Absence |
| `SUBMODELDISPIMM` | Sub Model Display (Immediate) | Show/hide submodel | **Submodel Def #** (int): Submodel ID<br>**Display** (enum): Show or hide the submodel |
| `SetHalfResTransparency` | Set Half Resolution Transparency | Control transparency resolution | **Half Resolution** (bool): Set half resolution |
| `SetResetSubmodelFlag` | Set ResetSubmodel Flag | Set ResetSubmodel Flag, used to trigger Reset from 'Reset Sub Model Display With Flag'. 'Submodel Key' and 'WrestlerID' conditions are optional | **Flag Value** (bool): Flag Value - true to activate reset behavior, false to ignore reset<br>**Submodel Key** (int): OPTIONAL : Submodel Key - leave at 0 to avoid condition, otherwise flag will only be set if submodel key matches<br>**Roster ID** (int): Roster ID (-2 for any)<br>**Costume ID** (stringhash32i): Costume ID (UNASSIGNED for any) |
| `SimpleBloodDecal` | SimpleBloodDecal | Apply simple Blood Decal on cast | **Cast** (int): Cast 1-n<br>**Body Blood** (enum): Body blood level<br>**Head Blood** (enum): Head blood level |
| `UnHideRingMat` | UnHideRingMat | UnHide ring mat |  |
| `UseIngameShadowTargets` | Use in game shadow targets | Control in game shadow targets | **UseInGame** (bool): Use in game shadow targets |
| `XBITOFF` | Hide actor (XBitOff) | Automatic Event Continuity | **Bit** (int): Leave set to 4 |
| `XBITON` | Show actor (XBitOn) | Automatic Event Continuity | **Bit** (int): Leave set to 4 |

### Sequence (31)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `SeqBlockAnimation` | (SB) Sequence Blocker Animation | Block Sequences with Animation Type blockers |  |
| `SeqBlockAnimation_Start` | (SB) Sequence Blocker Animation Start | Block Sequences with Animation Type blockers |  |
| `SeqBlockAnimation_Stop` | (SB) Sequence Blocker Animation Stop | (SB) Sequence Blocker Animation Stop |  |
| `SeqBlockPyro` | (SB) Sequence Blocker Pyro | Block Sequences with Pyro Type blockers |  |
| `SeqBlockPyro_Start` | (SB) Sequence Blocker Pyro Start | Block Sequences with Pyro Type blockers |  |
| `SeqBlockPyro_Stop` | (SB) Sequence Blocker Pyro Stop | (SB) Sequence Blocker Pyro Stop |  |
| `SeqBlockWhitelistAnimation` | (SB) Sequence Blocker Whitelist Animation | Force Allow Sequences with Animation Type blockers |  |
| `SeqBlockWhitelistAnimation_Start` | (SB) Sequence Blocker Whitelist Animation Start | Force Allow Sequences with Animation Type blockers |  |
| `SeqBlockWhitelistAnimation_Stop` | (SB) Sequence Blocker Whitelist Animation Stop | (SB) Sequence Blocker Whitelist Animation Stop |  |
| `SeqBlockWhitelistPyro` | (SB) Sequence Blocker Whitelist Pyro | Force Allow Sequences with Pyro Type blockers |  |
| `SeqBlockWhitelistPyro_Start` | (SB) Sequence Blocker Whitelist Pyro Start | Force Allow Sequences with Pyro Type blockers |  |
| `SeqBlockWhitelistPyro_Stop` | (SB) Sequence Blocker Whitelist Pyro Stop | (SB) Sequence Blocker Whitelist Pyro Stop |  |
| `SeqCameraAnimation` | (S) Camera Animation | Start Procedural Animated Camera - 2 keyframes |  |
| `SeqCameraAnimation_Start` | (S) Camera Animation Start | Start Procedural Animated Camera - 2 keyframes | **Cast ID** (int): Cast ID for relative motion<br>**Bone No** (int): Bone Index for relative motion<br>**Start From Previous Position** (bool): Start from previous Animated Camera position<br>**Position 1 X** (float): Camera Position 1 X<br>**Position 1 Y** (float): Camera Position 1 Y<br>**Position 1 Z** (float): Camera Position 1 Z<br>**Target 1 X** (float): Camera Target 1 X<br>**Target 1 Y** (float): Camera Target 1 Y<br>**Target 1 Z** (float): Camera Target 1 Z<br>**FOV 1** (float): Camera FOV 1<br>**Is Position 1 Relative** (bool): Pos1 relative to Cast/bone<br>**Is Target 1 Relative** (bool): Target1 relative to Cast/bone<br>**Use Bone 1 Rotation** (bool): Pos/target relative to bone rotation<br>**Refresh Start Pos** (bool): Update start position<br>**Position 2 X** (float): Camera Position 2 X<br>**Position 2 Y** (float): Camera Position 2 Y<br>**Position 2 Z** (float): Camera Position 2 Z<br>**Target 2 X** (float): Camera Target 2 X<br>**Target 2 Y** (float): Camera Target 2 Y<br>**Target 2 Z** (float): Camera Target 2 Z<br>**FOV 2** (float): Camera FOV 2<br>**Is Position 2 Relative** (bool): Pos2 relative to Cast/bone<br>**Is Target 2 Relative** (bool): Target2 relative to Cast/bone<br>**Use Bone 2 Rotation** (bool): Pos/target relative to bone rotation<br>**Refresh End Pos** (bool): Update end position<br>**Lerp Distance** (bool): Keep consistent distance to target |
| `SeqCameraAnimation_Stop` | SeqCameraAnimation_Stop | (S) Camera Animation Stop |  |
| `SeqCameraSwap` | (S) Camera Swap | Start Procedural Camera using preset |  |
| `SeqCameraSwap_Start` | (S) Camera Swap Start | Start Procedural Camera using preset | **Position X** (float): Camera World Position X (for non follow)<br>**Position Y** (float): Camera World Position Y (for non follow)<br>**Position Z** (float): Camera World Position Z (for non follow)<br>**Pitch** (float): Camera pitch (degrees)<br>**Yaw** (float): Camera yaw (degrees)<br>**Look At Wrestler** (bool): Look at wrestler (non follow)<br>**Follow Wrestler** (bool): Follow wrestler position at distance<br>**Follow Distance** (float): Distance from camera to wrestler (cm) (follow) |
| `SeqCameraSwap_Stop` | SeqCameraSwap_Stop | (S) Camera Swap Stop |  |
| `SeqCrowdReaction` | (S) Crowd Reaction | Play Crowd Reaction using EventSequenceManager | **Cast ID** (int): Cast Index<br>**Reaction** (string): Behavior Tree CrowdAI subtree name to trigger<br>**ReactionLevel** (float): Reaction Level controls percentage of crowd participating<br>**Crowd SFX** (string): Sfx to play with the Crowd Reaction, will use voltage override below<br>**Crowd SFX Voltage Override** (enum): Crowd State Override |
| `SeqLaserLights` | (S) Laser Lights | Temporary override of Laser Effects on the arena lights |  |
| `SeqLaserLights_Start` | (S) Laser Lights Start | Temporary override of Laser Effects on the arena lights | **Entrance** (bool): Enable Entrance Lasers<br>**Ceiling** (bool): Enable Ceiling Lasers<br>**Stadium** (bool): Enable Stadium Lasers<br>**SearchLight** (bool): Enable SearchLight Lasers |
| `SeqLaserLights_Stop` | SeqLaserLights_Stop | (S) Laser Lights Stop |  |
| `SeqLightShow` | (S) Light Show | Temporary override of LightShow using set Cutscene ID's lights. Use -1 for Lights Off |  |
| `SeqLightShow_Start` | (S) Light Show Start | Temporary override of LightShow using set Cutscene ID's lights. Use -1 for Lights Off | **Cutscene ID** (int): Override lightshow using this cutscene's lightshow |
| `SeqLightShow_Stop` | SeqLightShow_Stop | (S) Light Show Stop |  |
| `SeqPyro` | (S) Pyro VFX | Start a popcorn particle and associated SFX at a specific position |  |
| `SeqPyro_Start` | (S) Pyro VFX Start | Start a popcorn particle and associated SFX at a specific position | **Particle Path** (string): Full File path of .pkfx file relative to Assets/<br>**Position X** (float): Vfx World Position X (10cm)<br>**Position Y** (float): Vfx World Position Y (10cm)<br>**Position Z** (float): Vfx World Position Z (10cm)<br>**Rotation X** (float): Vfx Rotation Pitch (degrees)<br>**Rotation Y** (float): Vfx Rotation Yaw (degrees)<br>**Rotation Z** (float): Vfx Rotation Roll (degrees) |
| `SeqPyro_Stop` | SeqPyro_Stop | (S) Pyro VFX Stop |  |
| `SeqSfx` | (S) Wwise SFX | Start a WWise SFX | **Wwise SFX** (string): Wwise Audio Event |
| `SeqTaunt` | (S) Taunt | Play Taunt Animation using EventSequenceManager | **Cast ID** (int): Cast Index<br>**Animation** (string): Taunt Animation Tag to play (ex : test_TAUNT) |
| `SeqVfxOffset` | (SB) Sequence Stage VFX Offset | Offset the stage Sequence VFX for this cutscene | **ZOffset** (float): Sequence VFX offset (Z axis) |

### Ragdoll (26)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `DisableRagdollEnvironmentEnd` | Disable Ragdoll Environment End |  |  |
| `DisableRagdollEnvironmentStart` | Disable Ragdoll Environment Start |  | **BodyPart** (int): Body Part |
| `DisableRagdollGravity` | Disable Ragdoll Gravity | Disable ragdoll simulation gravity |  |
| `DisableRagdollGravityWindow` | Disable Ragdoll Gravity Window | Force disable ragdoll simulation gravity |  |
| `Disable_Ragdoll_Environment` | Disable Ragdoll Environment | Disables collision between ragdoll and the stage and prop collision layers |  |
| `EnableRagdollGravity` | Enable Ragdoll Gravity | Enable ragdoll simulation gravity |  |
| `Ragdoll` | Ragdoll | TBD | **Type** (int): TBD |
| `RagdollChangeBehaviorEnd` | End Ragdoll Behavior Change | End the Ragdoll Change of behavior window |  |
| `RagdollChangeBehaviorStart` | Ragdoll Change Behavior | Change the behavior of the ragdoll | **New Behavior** (int): Behavior to transition to<br>**Restrict to 2D** (bool): If true, will only apply the behavior change during 2D combat<br>**Restrict to HIAC** (bool): If true, will only apply the behavior change in HIAC matches |
| `RagdollChangeBehaviorWindow` | Change Ragdoll Behavior Window | Will transition ragdoll to new behavior |  |
| `RagdollDisableCollisionEnd` | Enable Ragdoll Collision | Re-enable body part collision per category |  |
| `RagdollDisableCollisionStart` | Disable Ragdoll Collision | Disable body part collision per category | **Part** (int): Part to disable collision<br>**All (Includes Self)** (bool): Disable collision with All Physics<br>**Landscape** (bool): Disable collision with Landscape<br>**Ropes** (bool): Disable collision with Ropes<br>**Characters** (bool): Disable collision with Characters<br>**Weapons** (bool): Disable collision with Weapons<br>**Invisible Landscape** (bool): Disable collision with Invisible Landscape |
| `RagdollDisableCollisionWindow` | Disable Ragdoll Collision Window | Will disable physics collision between the selected body part and the selected physical categories |  |
| `RagdollDisableSelfCollisionEnd` | Enable Ragdoll Self Collision | Re-Enable self body part collision |  |
| `RagdollDisableSelfCollisionStart` | Disable Ragdoll Self Collision | Disable self body part collision | **Part1** (int): Part to disable collision<br>**Part2** (int): Part to disable collision |
| `RagdollDisableSelfCollision_WINDOW` | Disable Ragdoll Self Collision Window | Will disable physics collision between the selected body parts |  |
| `RagdollDriveMode` | Set Ragdoll Drive Mode | Change the Ragdoll Drive Mode (Resets on next animation played) | **Mode** (enum): Ragdoll Drive Mode Preset<br>**Blend Duration** (int): The number of frames to blend from the current mode to the new mode before it reaches 100 pct<br>**Blend Ratio** (float): Blend Ratio between the Normal drive mode and selected drive mode.  1.0 = selected drive mode, 0.5 will be 50/50 blend between normal drive mode settings and selected drive mode settings |
| `RagdollKeyframeEnd` | Set Ragdoll Part Dynamic | Returns rigid body to dynamic state (collision response active again) |  |
| `RagdollKeyframeStart` | Set Ragdoll Part Keyframed | Treat a specific collision layer with a specific ragdoll rigid body part or group as Keyframed (no collision response will occur on the ragdoll) | **Part** (int): Body Part<br>**All (Includes Self)** (bool): Treat body as keyframed for All Physics collisions<br>**Landscape** (bool): Treat body as keyframed for  Landscape Physics collisions<br>**Ropes** (bool): Treat body as keyframed for  Rope Physics collisions<br>**Characters** (bool): Treat body as keyframed for  Character Physics collisions<br>**Weapons** (bool): Treat body as keyframed for  Weapon Physics collisions |
| `RagdollKeyframe_WINDOW` | Keyframe Ragdoll Part Window | Keyframe Ragdoll Part Window |  |
| `RagdollScaleEnd` | Unscale Ragdoll Part | Returns scaled rigid body to 1.0 scale |  |
| `RagdollScaleStart` | Scale Ragdoll Part | Scale a specific ragdoll rigid body part or group of parts | **Part** (int): Body Part<br>**Scale** (int): Scaling factor |
| `RagdollScale_WINDOW` | Scale Ragdoll Part Window | Scale Rigid Body Part Window |  |
| `RopeStiffnessBegin` | Begin Change Rope Stiffness | Change the stiffness of the rope when colliding with the ragdoll, default is ropes are loose | **Stiffness** (enum): Set the Stiffness of the ropes |
| `RopeStiffnessEnd` | End Change Rope Stiffness | Return to default rope stiffness when colliding with the ragdoll |  |
| `RopeStiffnessWindow` | Change Rope Stiffness Window | Change the stiffness of the rope when colliding with the ragdoll |  |

### Animation (25)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `BranchFromCarry` | Branch From Carry |  |  |
| `BranchIntoCarry` | Branch Into Carry |  |  |
| `ClearDescriptor` | Clear Descriptor | Clears a descriptor from the animated character | **Descriptor** (string): Name of descriptor |
| `DisableModifier` | Disable Modifier | Disables a modifier | **Modifier Name** (string): Name of the modifier to disable. |
| `EnableModifier` | Enable Modifier | Enables a modifier | **Modifier Name** (string): Name of the modifier to enable. |
| `EndVariableLock` | Release Variable Value | Allow the game to update a variable's value again. | **Variable** (string): Variable to release |
| `JumpFrameDefault` | Set Start Frame | TBD | **StepValue** (int): The value from the step - what it does is TBD |
| `LadderTableCorrectionEnd` | LadderTableCorrectionEnd | Clears the decriptor to allow for corrections and clears the condition. Based on the laddertableparam.pac |  |
| `LadderTableCorrectionStart` | LadderTableCorrectionStart | Creates a decriptor to allow for corrections and sets the condition. Based on the laddertableparam.pac | **Type** (int): The type for the condition<br>**Value** (float): The value for the condition |
| `LadderTableCorrection_Window` | LadderTableCorrection | Define window in anim where the ladder/table correction can occur |  |
| `Landing` | Landing | TBD |  |
| `PrebakeAnim_End` | End Prebake Anim | Finish playing back animation that contains or synchronizes with a prebake |  |
| `PrebakeAnim_Start` | Start Prebake Anim | Begin playing back animation that contains or synchronizes with a prebake |  |
| `PrebakeAnim_Window` | Prebake Anim Window | Prebaked animation playback |  |
| `RestartThreshold` | Restart Threshold | Defines boundary conditions for restarting looping states | **Variable** (string): Name of variable to watch<br>**Min Boundary** (float): Low end of range<br>**Max Boundary** (float): High end of range<br>**Restart Inside Range** (bool): If true, then values inside the range cause a restart |
| `STP` | SetPos (STP) | Set the character position in the ring | **Position** (int): Which ring position to use |
| `SetDescriptor` | Set Descriptor | Sets a descriptor on the animated character | **Descriptor** (string): Name of descriptor<br>**One shot** (bool): If true, descriptor will be cleared after the next PlayState |
| `StartVariableLock` | Freeze Variable Value | Prevent the game from updating a variable's value during this state. | **Variable** (string): Variable to lock |
| `TimeMarker_A` | Time Marker A | Timing marker for transition selection |  |
| `TimeMarker_B` | Time Marker B | Timing marker for transition selection |  |
| `TimeMarker_C` | Time Marker C | Timing marker for transition selection |  |
| `TransitionSettings` | Transition Settings | Transition Settings | **Root Scale XZ Initial** (int): XZ Initial Scale<br>**Root Scale XZ Movement** (int): XZ Movement Scale<br>**Root Scale Y Initial** (int): Y Initial Scale<br>**Root Scale Y Movement** (int): Y Movement Scale<br>**Root Movement** (enum): How to process Root Movement<br>**Ignore X** (bool): Ignore Hips X translate when blending with new animation<br>**Ignore Y** (bool): Ignore Hips Y translate when blending with new animation<br>**Ignore Z** (bool): Ignore Hips Z translate when blending with new animation<br>**Sync to Partner X** (bool): Set Hips X translate to the same value as Target Character<br>**Sync to Partner Y** (bool): Set Hips Y translate to the same value as Target Character<br>**Sync to Partner Z** (bool): Set Hips Z translate to the same value as Target Character<br>**Root Reaction Table** (int): Root Reaction Table |
| `TransitionStartFrame` | Set Transition Start Frame | Start frame to use if coming after an attack transition, THIS CAN NOT BE 0 |  |
| `UseStartRootScaleCorrection` | Use Start Root Scale Correction | Offset FBIK root by the difference between scaled and unscaled anim origins on fullbody animation start |  |
| `auto_replay` | auto_replay | TBD | **Flags** (int): TBD |

### Global_PostProcess (24)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `BloomControl` | BloomControl | Cutscene.BloomControl : Control Bloom Parameters |  |
| `BloomControl_Start` | BloomControl_Start | Cutscene.BloomControl Start : Control Bloom Parameters | **StartThreshold** (int): Start Threshold<br>**EndThreshold** (int): End Threshold<br>**StartMultiplier** (int): Start Multiplier<br>**EndMultiplier** (int): End Multiplier |
| `BloomControl_Stop` | BloomControl_Stop | Cutscene.BloomControl Stop |  |
| `ColorFilter` | ColorFilter | Cutscene.ColorFilter : Apply a Color Filter Effect |  |
| `ColorFilterFade` | ColorFilterFade | Cutscene.ColorFilterFade : Apply a Color Filter Effect With Fade In / Fade Out |  |
| `ColorFilterFade_Start` | ColorFilterFade_Start | Cutscene.ColorFilterFade Start : Apply a Color Filter Effect With Fade In / Fade Out | **BlendType** (int): Blend Type : 0=standard, 1=add, 3=multiply...<br>**R** (int): Red<br>**G** (int): Green<br>**B** (int): Blue<br>**A** (int): Alpha<br>**Fade In** (int): Fade In Frames<br>**Fade Out** (int): Fade Out Frames |
| `ColorFilterFade_Stop` | ColorFilterFade_Stop | Cutscene.ColorFilterFade Stop |  |
| `ColorFilter_Start` | ColorFilter_Start | Cutscene.ColorFilter Start : Apply a Color Filter Effect | **BlendType** (int): Blend Type : 0=standard, 1=add, 3=multiply...<br>**R** (int): Red<br>**G** (int): Green<br>**B** (int): Blue<br>**A** (int): Alpha<br>**Flag** (int): Fade flags : 0 blink on, 1 blink off, 2 fade in, 3 fadeout, 4 fixed |
| `ColorFilter_Stop` | ColorFilter_Stop | Cutscene.ColorFilter Stop |  |
| `CrossLensFilterControl` | CrossLensFilterControl | Cutscene.CrossLensFilterControl : Control Bloom Parameters |  |
| `CrossLensFilterControl_Start` | CrossLensFilterControl_Start | Cutscene.CrossLensFilterControl Start : Enable Cross Lens Filter |  |
| `CrossLensFilterControl_Stop` | CrossLensFilterControl_Stop | Cutscene.CrossLensFilterControl Stop |  |
| `OvalBlur` | OvalBlur | Cutscene.OvalBlur : Enable Oval Blur |  |
| `OvalBlur_Start` | OvalBlur_Start | Cutscene.OvalBlur Start : Enable Oval Blur |  |
| `OvalBlur_Stop` | OvalBlur_Stop | Cutscene.OvalBlur Stop |  |
| `PostProcess` | PostProcess | Cutscene.PostProcess : Apply a Post Process Effect |  |
| `PostProcess_Start` | PostProcess_Start | Cutscene.PostProcess Start : Apply a Post Process Effect | **PostProcessFileID** (int): Post Process File to apply |
| `PostProcess_Stop` | PostProcess_Stop | Cutscene.PostProcess Stop |  |
| `PropTBFRTransparency` | PropTBFRTransparency | Cutscene.PropTBFRTransparency : Video Overlay Effect. Deprecated : Use PropTBFRTransparency_Windowed instead |  |
| `PropTBFRTransparency_Start` | PropTBFRTransparency_Start | Cutscene.PropTBFRTransparency Start : Apply a Color Filter Effect | **PropNumber** (int): Prop Number |
| `PropTBFRTransparency_Stop` | PropTBFRTransparency_Stop | Cutscene.PropTBFRTransparency Stop |  |
| `VideoOverlay` | VideoOverlay | Cutscene.VideoOverlay : Video Overlay Effect. Deprecated : Use VideoOverlay_Windowed instead |  |
| `VideoOverlay_Start` | VideoOverlay_Start | Cutscene.VideoOverlay Start : Start a fullscreen video overlay | **Video Id** (int): VideoId<br>**Auto End** (bool): Terminate cutscene when video ends |
| `VideoOverlay_Stop` | VideoOverlay_Stop | Cutscene.VideoOverlay Stop |  |

### Physics (23)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `BeltSimulationMode_End` | Belt Simulation Mode End | Reset belt simulation mode (ingame/non-cutscene) |  |
| `BeltSimulationMode_Start` | Belt Simulation Mode Start | Set belt simulation mode (ingame/non-cutscene) | **Simulation Mode** (enum): Sides defined in belt space |
| `BeltSimulationMode_Window` | Belt Simulation Mode Window | Override belt simulation rigidbody mask |  |
| `ChangeCloth` | ChangeCloth | TBD | **Mode** (int): TBD |
| `CharSlope` | Character Slope correction | Character slope correction | **Correction** (int): Active |
| `ClothAnim` | yCloth animation | yCloth - Cloth anim | **Animation ID** (int): UNKNOWN<br>**Animation Strength** (int): UNKNOWN<br>**Frame** (int): UNKNOWN |
| `ClothBelt` | Cloth Belt | Show/Hide meshes based on their ShowIfBeltOn flags | **Belt On/Off** (int): Is the belt attached to the waist? |
| `ClothForce` | ClothForce | yCloth - Cloth force | **Pattern Code** (int): UNKNOWN<br>**Gravity** (float): Range: [-10.0, 10.0]<br>**Air Drag** (float): Range: [0.0, 1.0]<br>**Weight** (float): Range: [0.0, 1.0] |
| `ClothFreeze` | Cloth Freeze | Freeze Cloth physics |  |
| `ClothGravity` | ClothGravity | yCloth - change gravity | **Pattern Code** (int): Pattern Code<br>**Gravity** (float): Range: [-10.0, 10.0]<br>**X** (float): Direction<br>**Y** (float): Direction<br>**Z** (float): Direction |
| `ClothPattern` | ClothPattern | TBD | **Pattern Code** (int): TBD<br>**On/Off** (int): TBD |
| `ClothPause` | Cloth Pause | Pause/Resume Cloth physics with its sim's name | **Sim Mesh Name** (string): Target sim mesh's name<br>**Set Pause** (bool): Flag of being paused or not |
| `ClothReset` | Cloth Reset | Reset Cloth physics |  |
| `ClothResetCond` | Cloth Reset (Conditional) | Reset Cloth physics (CAVID only) |  |
| `ClothRuntimeCol_Off` | Cloth runtime collision Off (ClothRuntimeCol_Off) | Cloth collision off | **Type** (int): UNKNOWN<br>**Collision Part** (int): UNKNOWN<br>**Target (Cast number)** (int): UNKNOWN |
| `ClothRuntimeCol_On` | Cloth runtime collision On (ClothRuntimeCol_On) | Cloth collision on | **Type** (int): UNKNOWN<br>**Collision Part** (int): UNKNOWN<br>**Target (Cast number)** (int): UNKNOWN |
| `ClothWind` | ClothWind | yCloth - change wind | **Pattern Code** (int): Pattern Code<br>**MinIntensity** (float): Range: [-10.0, 10.0]<br>**MaxIntensity** (float): Range: [-10.0, 10.0]<br>**Angle** (float): Range: [-180.0, 180.0]<br>**X** (float): Direction<br>**Y** (float): Direction<br>**Z** (float): Direction |
| `EnablePropPartnerCollision_End` | Enable Prop/Partner Collision End | Stops allowing a prop to collide with its character partner's ragdoll |  |
| `EnablePropPartnerCollision_Start` | Enable Prop/Partner Collision Start | Allows a prop to collide with its character partner's ragdoll |  |
| `EnablePropPartnerCollision_Window` | Enable Prop/Partner Collision Window | Allows a prop to collide with its character partner's ragdoll |  |
| `PropSlope` | Prop Slope correction | Prop slope correction | **Correction** (int): Active |
| `SetResetThreshold` | Set Cloth Auto-Reset Threshold | Set the threshold distance of automatic physic reset | **Distance** (float): UNKNOWN |
| `TableDebrisDynamic` | Set Table Debris Dynamic | Make debris on table dynamic |  |

### Collision (22)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `CapsuleCollisionDisable_Window` | Capsule Collision Disable Window | Disable capsule collision |  |
| `CapsulePropCollisionPriority_Window` | Use Prop Collision Priority Window | Use Prop Collision Priority |  |
| `Capsule_Window` | Capsule Window | Make character invincible |  |
| `CollateralCollisionWindow` | Collateral Collision Window | Allows Collateral Collisions with unsynced characters other than the target. |  |
| `CollateralCollisionWindowEnd` | Collateral Collision Window End |  |  |
| `CollateralCollisionWindowStart` | Collateral Collision Window Start |  | **Should Collide With Target** (bool): If the collision behavior should occur with the target and not just other unsynced characters.<br>**Core Hp Damage** (int): Core HP Damage Amount<br>**Shock Damage** (int): Shock Damage Amount |
| `DisableCapsuleCollision` | Disable Capsule Collision |  | **All** (bool)<br>**Landscape** (bool)<br>**Ropes** (bool)<br>**Props** (bool)<br>**Characters** (bool)<br>**Target** (bool) |
| `DisableFixedMovement` | Disable Fixed Movement |  |  |
| `DisableForceTargetCollision` | Disable Force Target Collision |  |  |
| `EnableCapsuleCollision` | Enable Capsule Collision |  |  |
| `EnableFixedMovement` | Enable Fixed Movement |  |  |
| `EnableForceTargetCollision` | Enable Force Target Collision |  |  |
| `EndCapsule` | End Capsule |  |  |
| `EndSetGravity` | End Set Gravity |  |  |
| `FixedMovement_Window` | Fixed Movement Window | Set character root motion as fixed |  |
| `ForceTargetCollision_Window` | Force Target Collision Window | Force Target collision |  |
| `RingShake` | Ring Shake | Shake the ring with the desired force level | **Shake Amount** (enum): Size of the Ring Shake |
| `SetGravity_Window` | Set Gravity Window | Set Gravity |  |
| `StartCapsule` | Start Capsule |  | **CapsuleHeight** (float): Capsule Height, 0 uses default<br>**CapsuleRadius** (float): Capsule Radius, 0 uses default<br>**CapsuleShape** (int): Capsule Shape |
| `StartSetGravity` | Start Set Gravity |  | **GravityVal** (enum): Set gravity status |
| `UsePropCollisionPriority` | Use Prop Collision Priority |  |  |
| `UseStandardCollisionPriority` | Use Standard Collision Priority |  |  |

### Global_Audio (18)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `BgmByCastIndex` | BgmByCastIndex | Cutscene.BgmByCastIndex : Start Background Music by Roster ID |  |
| `BgmByCastIndex_Start` | BgmByCastIndex_Start | Cutscene.BgmByCastIndex Start :  Start particle emitter on cast / at WorldPosition if cast is invalid | **CastIndex** (int): Cast Index<br>**DontStopOnEndFrame** (bool): Don't stop on end frame |
| `BgmByCastIndex_Stop` | BgmByCastIndex_Stop | Cutscene.BgmByCastIndex Stop |  |
| `BgmByRosterID` | BgmByRosterID | Cutscene.BgmByRosterID : Start Background Music by Roster ID |  |
| `BgmByRosterID_Start` | BgmByRosterID_Start | Cutscene.BgmByRosterID Start :  Start particle emitter on cast / at WorldPosition if cast is invalid | **RosterID** (int): Roster ID<br>**DontStopOnEndFrame** (bool): Don't stop on end frame |
| `BgmByRosterID_Stop` | BgmByRosterID_Stop | Cutscene.BgmByRosterID Stop |  |
| `CrowdVoltage` | CrowdVoltage | Cutscene.Voltage : Crowd voltage values | **Value** (int): Crowd Voltage Value |
| `MusicManagerStop` | MusicManagerStop | Cutscene.MusicManagerStop Event | **Fade Time** (int): Fade Time |
| `TableDialogData` | TableDialogData | Cutscene.TableDialogData | **Value** (int): Dialog Value<br>**GroupID** (int): Group ID<br>**ID** (int): WWise object ID |
| `TableEventData` | TableEventData | Cutscene.TableEventData : Play Sfx from table | **Type** (int): Type<br>**Name** (string)<br>**GroupID** (int): Group ID<br>**ID** (int): WWise object ID |
| `TablePlayerMusic` | TablePlayerMusic | Cutscene.TablePlayerMusic : Start a specific music associated to the Roster ID |  |
| `TablePlayerMusic_Start` | TablePlayerMusic_Start | Cutscene.TablePlayerMusic Start :  Start particle emitter on cast / at WorldPosition if cast is invalid | **RosterId** (int): Roster ID<br>**Attire** (int): Attire No<br>**Variant** (int): Variant No<br>**StableId** (int): Stable ID<br>**MusicMode** (enum): Music Mode<br>**Duration** (int): Duration<br>**Preloaded** (int): Preloaded<br>**DontStopOnEndFrame** (bool): Don't stop on end frame |
| `TablePlayerMusic_Stop` | TablePlayerMusic_Stop | Cutscene.TablePlayerMusic Stop |  |
| `TableRTPCData` | TableRTPCData | Cutscene.TableRTPCData : Change RTPC value | **Value** (int): RTPC Value<br>**GroupID** (int): RTPC Object<br>**ID** (int): WWise object ID |
| `TableSSVO_ENT_VICData` | TableSSVO_ENT_VICData | Cutscene.TableSSVO_ENT_VICData | **GroupID** (int): Group ID<br>**ID** (int): WWise object ID<br>**Superstar Persona 1** (int): Superstar Persona 1<br>**Superstar Persona 2** (int): Superstar Persona 2<br>**Superstar Persona 3** (int): Superstar Persona 3<br>**Superstar Persona 4** (int): Superstar Persona 4<br>**SSVO Version** (int): SSVO Version<br>**SSVO Sequence** (int): SSVO Sequence |
| `TableSfxData` | TableSfxData | Cutscene.TableSfxData : Play Sfx from table | **SFX** (string)<br>**ID** (int): WWise object ID |
| `VoltageCrowdOverride` | VoltageCrowdOverride | Cutscene.VoltageCrowdOverride : Change crowd voltage behavior | **Value** (enum): Crowd State Override |
| `WWiseSwitchData` | WWiseSwitchData | Cutscene.WWiseSwitchData Event | **Switch Group** (string): e.g. CROWD_POSITIVE_NEGATIVE<br>**Name** (string): e.g. For crowd use POSITIVE or NEGATIVE<br>**WWiseObject** (int): WWiseObject |

### Global_Titantron (18)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `EntireScreenTitantron` | EntireScreenTitantron | Cutscene.EntireScreenTitantron : Play titantron movie for current team |  |
| `EntireScreenTitantron_Start` | EntireScreenTitantron_Start | Cutscene.EntireScreenTitantron Start :  Play titantron movie for current team | **FadeType** (enum): Fade Type |
| `EntireScreenTitantron_Stop` | EntireScreenTitantron_Stop | Cutscene.EntireScreenTitantron Stop |  |
| `SetEnableTitan` | SetEnableTitan | Cutscene.SetEnableTitan : Set Titantron display values - 0 : off, 1 : on |  |
| `SetEnableTitan_Start` | SetEnableTitan_Start | Cutscene.SetEnableTitan Start :  Set Titantron display values - 0=default, 1=off, 2=on | **Titantron** (int): Titantron display<br>**Minitron** (int): Minitron display<br>**Wall** (int): Wall display<br>**Header** (int): Header display<br>**Banner** (int): Banner display<br>**Apron** (int): Apron display<br>**Ramp** (int): Ramp display<br>**Ring** (int): Ring display<br>**Barricade** (int): Barricade display |
| `SetEnableTitan_Stop` | SetEnableTitan_Stop | Cutscene.SetEnableTitan Stop |  |
| `TitantronByCastIndex` | TitantronByCastIndex | Cutscene.TitantronByCastIndex : Play titantron of cast member |  |
| `TitantronByCastIndex_Start` | TitantronByCastIndex_Start | Cutscene.TitantronByCastIndex Start :  Play titantron of cast member | **CastIndex** (int): Cast Index<br>**SceneNumber** (int): Scene Number<br>**FrameNumber** (int): Frame Number<br>**DontStopOnEndFrame** (bool): Don't stop on end frame<br>**Package Type** (enum): Primary/Secondary |
| `TitantronByCastIndex_Stop` | TitantronByCastIndex_Stop | Cutscene.TitantronByCastIndex Stop |  |
| `TitantronByMovieNumber` | TitantronByMovieNumber | Cutscene.TitantronByMovieNumber : Play titantron movie |  |
| `TitantronByMovieNumber_Start` | TitantronByMovieNumber_Start | Cutscene.TitantronByMovieNumber Start :  Play titantron movie | **MovieNumber** (int): Movie Number<br>**SceneNumber** (int): Scene Number<br>**FrameNumber** (int): Frame Number<br>**DontStopOnEndFrame** (bool): Don't stop on end frame |
| `TitantronByMovieNumber_Stop` | TitantronByMovieNumber_Stop | Cutscene.TitantronByMovieNumber Stop |  |
| `TitantronByRosterID` | TitantronByRosterID | Cutscene.TitantronByRosterID : Play titantron of specific roster ID |  |
| `TitantronByRosterID_Start` | TitantronByRosterID_Start | Cutscene.TitantronByRosterID Start :  Play titantron of roster ID | **RosterID** (int): Roster ID<br>**SceneNumber** (int): Scene Number<br>**FrameNumber** (int): Frame Number<br>**DontStopOnEndFrame** (bool): Don't stop on end frame<br>**Package Type** (enum): Primary/Secondary |
| `TitantronByRosterID_Stop` | TitantronByRosterID_Stop | Cutscene.TitantronByRosterID Stop |  |
| `TitantronByTeam` | TitantronByTeam | Cutscene.TitantronByTeam : Play titantron movie for current team |  |
| `TitantronByTeam_Start` | TitantronByTeam_Start | Cutscene.TitantronByTeam Start :  Play titantron movie for current team | **SceneNumber** (int): Scene Number<br>**FrameNumber** (int): Frame Number<br>**DontStopOnEndFrame** (bool): Don't stop on end frame<br>**Package Type** (enum): Primary/Secondary |
| `TitantronByTeam_Stop` | TitantronByTeam_Stop | Cutscene.TitantronByTeam Stop |  |

### Global_VFX (18)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `Alembic` | Alembic | Alembic Animation |  |
| `Alembic_Start` | Alembic_Start | Start Alembic Animation | **Cast** (int): Alembic CastId<br>**Animation** (int): Alembic Animation ID |
| `Alembic_Stop` | Alembic_Stop | Stop Alembic Animation |  |
| `BloodDecal` | BloodDecal | Cutscene.BloodDecal : Apply Cutscene Blood Decal on cast |  |
| `BloodDecal_Start` | BloodDecal_Start | Cutscene.BloodDecal Start : Apply Cutscene Blood Decal on cast | **UV_Left** (float): UV_Left<br>**UV_Right** (float): UV_Right<br>**UV_Top** (float): UV_Top<br>**UV_Bottom** (float): UV_Bottom<br>**Decal_Index** (int): Decal_Index<br>**Player_Index** (int): Player_Index<br>**Texture** (stringhash): Texture |
| `BloodDecal_Stop` | BloodDecal_Stop | Cutscene.BloodDecal Stop |  |
| `ColorConversion` | ColorConversion | Color Conversion |  |
| `ColorConversion_Start` | ColorConversion_Start | Color Conversion Start | **Type** (enum): Conversion Type<br>**Orange Sepia** () |
| `ColorConversion_Stop` | ColorConversion_Stop | Color Conversion Stop |  |
| `GreenMist` | GreenMist | Cutscene.GreenMist : Apply Cutscene Green Mist, similar to blood decal |  |
| `GreenMist_Start` | GreenMist_Start | Cutscene.GreenMist Start : Apply Cutscene Green Mist | **UV_Left** (float): UV_Left<br>**UV_Right** (float): UV_Right<br>**UV_Top** (float): UV_Top<br>**UV_Bottom** (float): UV_Bottom<br>**Decal_Index** (int): Decal_Index<br>**Player_Index** (int): Player_Index<br>**Texture** (stringhash): Texture<br>**Mist_Color_R** (int): Red<br>**Mist_Color_G** (int): Green<br>**Mist_Color_B** (int): Blue |
| `GreenMist_Stop` | GreenMist_Stop | Cutscene.GreenMist Stop |  |
| `TableParticleEmitter` | TableParticleEmitter | Cutscene.TableParticleEmitter : Start particle emitter on cast / at WorldPosition if cast is invalid |  |
| `TableParticleEmitter_Start` | TableParticleEmitter_Start | Cutscene.TableParticleEmitter Start :  Start particle emitter on cast / at WorldPosition if cast is invalid | **RtcsSlot** (int): Rtcs Slot<br>**ParticleId** (int): ParticleID<br>**CastId** (int): CastId<br>**BoneNumber** (int): BoneNumber<br>**DestroyVanish** (int): DestroyVanish<br>**SfxSoundId** (int): SfxSoundId<br>**SfxSoundLoopFlag** (int): SfxSoundLoopFlag<br>**VibrationSoundId** (int): VibrationSoundId<br>**VibrationLoopFlag** (int): VibrationLoopFlag<br>**WorldPositionX** (float): WorldPositionX<br>**WorldPositionY** (float): WorldPositionY<br>**WorldPositionZ** (float): WorldPositionZ<br>**ElapsedFrames** (int): Elapsed Frames for particle offset |
| `TableParticleEmitter_Stop` | TableParticleEmitter_Stop | Cutscene.TableParticleEmitter Stop |  |
| `TargetedParticleEmitter` | TargetedParticleEmitter | TargetedParticleEmitter : Start particle emitter on cast / at WorldPosition if cast is invalid, target Cast and Bone |  |
| `TargetedParticleEmitter_Start` | TargetedParticleEmitter_Start | Cutscene.TargetedParticleEmitter Start :  Start particle emitter on cast / at WorldPosition if cast is invalid, target Cast and Bone | **RtcsSlot** (int): Rtcs Slot<br>**ParticleId** (int): ParticleID<br>**Source CastId** (int): CastId<br>**Source BoneNumber** (int): BoneNumber<br>**Target CastId** (int): Target CastId<br>**Target Bone** (stringhash)<br>**DestroyVanish** (int): DestroyVanish<br>**SfxSoundId** (int): SfxSoundId<br>**SfxSoundLoopFlag** (int): SfxSoundLoopFlag<br>**VibrationSoundId** (int): VibrationSoundId<br>**VibrationLoopFlag** (int): VibrationLoopFlag<br>**WorldPositionX** (float): WorldPositionX<br>**WorldPositionY** (float): WorldPositionY<br>**WorldPositionZ** (float): WorldPositionZ<br>**ElapsedFrames** (int): Elapsed Frames for particle offset |
| `TargetedParticleEmitter_Stop` | TargetedParticleEmitter_Stop | Cutscene.TargetedParticleEmitter Stop |  |

### Attach (15)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `A_Off` | A_Off | Detach Prop |  |
| `AttachWaistBelt` | Attach Waist Belt | Attach belt to character waist |  |
| `CONST_W2_ON` | Weapon 2 constraint On (Deprecated) | OLD Constrain prop to character | **Joint** (enum): Character bone to attach to<br>**Attach Point** (int): Attach point on prop<br>**X** (float): X coordinate<br>**Y** (float): Y coordinate<br>**Z** (float): Z coordinate<br>**Blend Frames** (int): Number of fade-in frames<br>**Cast Number** (int): Character cast number |
| `CONST_W_OFF` | Weapon constraint Off (Deprecated) | OLD Un-Constrain prop to character | **Joint** (enum): Character bone to detach from<br>**Blend Frames** (int): Number of fade-off frames |
| `CONST_W_ON` | Weapon constraint On (Deprecated) | OLD Constrain prop to character | **Joint** (enum): Character bone to attach to<br>**Attach Point** (int): Attach point on prop<br>**X** (float): X coordinate<br>**Y** (float): Y coordinate<br>**Z** (float): Z coordinate<br>**Blend Frames** (int): Number of fade-in frames |
| `EnvObj_Attach_OFF` | Stop corner post attach | Detach from corner posts | **Attach Point** (int): Attach point on the character<br>**Corner post AP** (int): Attach point on the corner post<br>**Blend Frames** (int): Number of fade-in frames |
| `EnvObj_Attach_ON` | Start corner post attach | Attach to corner posts | **Attach Point** (int): Attach point on the character<br>**Corner post AP** (int): Attach point on the corner post<br>**Blend Frames** (int): Number of fade-in frames |
| `EnvObj_Attach_Window` | Corner Post Attach Window | Attach to corner post window |  |
| `EnvObj_Offset_OFF` | Stop corner post offset | Detach from corner posts | **Attach Point** (enum): Attach point on the character<br>**Blend Frames** (int): Number of fade-in frames |
| `EnvObj_Offset_ON` | Start corner post offset | Attach to corner posts | **Attach Point** (enum): Attach point on the character<br>**Attach Type** (enum): Attach to side or top<br>**Corner Post Offset** (float): Offset distance in CM<br>**LED Post Offset** (float): Offset distance in CM<br>**Blend Frames** (int): Number of fade-in frames |
| `EnvObj_Offset_Window` | Corner Post Offset Window | Apply offset to corner post attach |  |
| `HKWP_CONST_Off` | Havok Weapon Constraint Off | UNKNOWN |  |
| `HkWp_Force_Off` | Havok Weapon Off | UNKNOWN |  |
| `SetCast` | SetCast (event) | UNKNOWN | **Cast Number** (int): Character cast number |
| `SetCast_InGame` | SetCast (ingame) | UNKNOWN | **Cast Number** (int): Character cast number<br>**NotDeleteSync** (int): TBD |

### Deprecated (15)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `AOff` | AOff | UNKNOWN |  |
| `AOn` | AOn | UNKNOWN | **UNKNOWN** (int): UNKNOWN |
| `COL_SCALE_OFF` | CollisionScale | Scale body part(s) collision Off | **Part** (int): Part to scale collision<br>**Scale** (float): Scaling factor [0 ... 2.5] |
| `COL_SCALE_ON` | CollisionScale | Scale body part(s) collision On | **Part** (int): Part to scale collision<br>**Scale** (float): Scaling factor [0 ... 2.5] |
| `COL_SCALE_WINDOW` | Collision Scale Window | Scale body part(s) collision active window |  |
| `DispLensFlare` | Lens Flares (OldGen) | Display lens flares | **Display Lens Flares** (enum): Display Lens Flares? |
| `Excite` | Excite | TBD | **Flag** (int): TBD |
| `HandCollision` | Hand Collision | Changing hand/finger collision shape | **LR** (int)<br>**Hand** (int)<br>**Finger** (int) |
| `HitBuffBegin` | Hit Buff Start | Open buff on hit window | **Type** (string): Buff to apply |
| `HitBuffEnd` | Hit Buff End | Close buff on hit window |  |
| `HitBuff_Window` | HitBuff | Define window for buff on hit |  |
| `LinkPBeltEx` | Link Belt Ex | TBD | **BoneID** (int): Bone Number |
| `StageCommentarySeatOMGReflect_End` | StageCommentarySeatOMGReflect End |  |  |
| `StageCommentarySeatOMGReflect_Start` | StageCommentarySeatOMGReflect Start |  | **ReflectScale** (float) |
| `rope_h` | Rope h | UNKNOWN | **value** (enum): UNKNOWN |

### Global_Other (15)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `InteractiveInput` | InteractiveInput | Cutscene.InteractiveInput : Interactive Input |  |
| `InteractiveInput_Start` | InteractiveInput_Start | Cutscene.InteractiveInput Start : Interactive Input | **TypeNumber** (int): Type Number<br>**DefaultJump** (int): Default Jump<br>**SelectAJump** (int): Select A Jump<br>**SelectBJump** (int): Select B Jump<br>**SelectCJump** (int): Select C Jump<br>**SelectDJump** (int): Select D Jump |
| `InteractiveInput_Stop` | InteractiveInput_Stop | Cutscene.InteractiveInput Stop |  |
| `OffsetStageToFloor` | OffsetStageToFloor | Cutscene.OffsetStageToFloor : Change Stage To Floor Offset |  |
| `OffsetStageToFloor_Start` | OffsetStageToFloor_Start | Cutscene.OffsetStageToFloor Start : Change Stage To Floor Offset | **ZOffset** (float): Z Offset |
| `OffsetStageToFloor_Stop` | OffsetStageToFloor_Stop | Cutscene.OffsetStageToFloor Stop |  |
| `ScreenCapture` | ScreenCapture | Cutscene.ScreenCapture : Change Stage To Floor Offset |  |
| `ScreenCapture_Start` | ScreenCapture_Start | Cutscene.ScreenCapture Start : Change Stage To Floor Offset |  |
| `ScreenCapture_Stop` | ScreenCapture_Stop | Cutscene.ScreenCapture Stop |  |
| `SetEnableHavokCollision` | SetEnableHavokCollision | Cutscene.SetEnableHavokCollision : Enable Havok Collision |  |
| `SetEnableHavokCollision_Start` | SetEnableHavokCollision_Start | Cutscene.SetEnableHavokCollision Start : Enable Havok Collision on cast | **CastNumber** (int): Cast Number |
| `SetEnableHavokCollision_Stop` | SetEnableHavokCollision_Stop | Cutscene.SetEnableHavokCollision Stop |  |
| `TitleMatch2DAnimation` | Title Match 2D Animation | Start Title Belt 2D animation for custom belts. Type 1 for first part, Type 2 for second |  |
| `TitleMatch2DAnimation_Start` | TitleMatch2DAnimation_Start | Start Title Belt 2D animation for custom belts. Type 1 for first part, Type 2 for second | **Type** (int): Title Animation Type : 1=first part (ex CS 29001), 2=second part (ex CS 29002) |
| `TitleMatch2DAnimation_Stop` | TitleMatch2DAnimation_Stop | TitleMatch2DAnimation Stop |  |

### Reversal (15)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `DisableReversal_Window` | Disable Reversal Window | Disable minor reversal opportunities during this window |  |
| `Disable_Reversal` | Disable Reversal | Prevent minor reversal opportunities |  |
| `Enable_Reversal` | Enable Reversal | Allow minor reversal opportunities |  |
| `ForceEnableReversal_Off` | Force Enable Reversal Off | Force enable reversal opportunities (OFF) |  |
| `ForceEnableReversal_On` | Force Enable Reversal On | Force enable reversal opportunities (ON) |  |
| `ForceEnableReversal_Window` | Force Enable Reversal Window | Force enable reversal opportunities during this window |  |
| `MajorReversal_Branch` | MajorReversal_Branch |  | **WindowIndex** (int): WindowIndex |
| `MajorReversal_End` | MajorReversal_End |  | **WindowIndex** (int): WindowIndex |
| `MajorReversal_Start` | MajorReversal_Start |  | **WindowIndex** (int): WindowIndex |
| `MajorReversal_Window` | MajorReversal Window | Define window in anim where major reversal input can be recieved |  |
| `MinorReversal_End` | MinorReversal_End |  |  |
| `MinorReversal_Start` | MinorReversal_Start |  |  |
| `PerfectReversalStart` | Perfect Reversal Start | Perfect reversal window open. Shares close with the enclosing Reversal Window. Should never be placed outside a Reversal Window. |  |
| `ReversalInterrupt` | Reversal Interrupt | Wait for this event to execute a successful reversal, if present. Otherwise execute immediately. |  |
| `ReversalWindow_Start` | MinorReversal_Window |  |  |

### Runin (15)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `CharacterHideDisplay_End` | CharacterHideDisplay_End |  |  |
| `CharacterHideDisplay_Start` | CharacterHideDisplay_Start |  | **CharacterType** (enum): What type of character to hide<br>**CharacterLocation** (enum): The location of the characters that will be hidden |
| `CharacterHideDisplay_Window` | CharacterHideDisplay_Window |  |  |
| `ClearBeltPosition` | ClearBeltPosition | The belt is no longer going to be relevant if a runin occurs | **BeltNumber** (int): There could be multiple belts, which one is this referring to |
| `ClearWeaponTakeover` | ClearWeaponTakeover | Set on the weapon cast animdef, this weapon will no longer carry over to gameplay |  |
| `DisableRunin` | DisableRunin | Prevent anymore breakout/runin attempts for the remainder of the cutscene |  |
| `EnableRunin` | EnableRunin | The first time a runin is allowed to be triggered |  |
| `HoldingWeapon` | HoldingWeapon | This cast member is holding a weapon in their hand | **Hand** (enum): 0 = left hand, 1 = right hand<br>**CastNumber** (int): The weapon's cast number |
| `MoveOpponentToRingside` | MoveOpponentToRingside | Move a specific opponent waiting in the ring to ringside | **Person** (enum): Which person waiting in the ring should exit to ringside<br>**RopeToExit** (enum): The rope the wrestler will use to exit to ringside |
| `RestrictRunin` | RestrictRunin | Prevent anymore breakout/runin attempts for the remainder of the cutscene | **Option** (enum) |
| `RuninLocation` | Runin Location | The location where a runin will be triggered if one has been queued when this is hit | **Location** (stringhash): Which location will be used |
| `SetBeltPosition` | SetBeltPosition | Where is the belt located?  Only needed when it's going to be used as a weapon | **BeltNumber** (int): There could be multiple belts, which one is this referring to<br>**Position** (enum): Left hand, Right hand, Left shoulder, Right shoulder |
| `SetPropFreezePose` | SetPropFreezePose | Freeze this prop and its animation in place, carries over to gameplay |  |
| `SetWeaponTakeover` | SetWeaponTakeover | What to do with a held weapon when the character is attacked, should be placed on the weapon cast animdef | **Behavior** (enum): 0: Fall 1: Attach (until attacked): 2 Bike and Wyatt chair etc<br>**PropState** (enum): Set Propstate of prop for takeovers |
| `StopHoldingWeapon` | StopHoldingWeapon | This cast member is no longer holding a weapon |  |

### Crowd (13)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `Crowd_ArmHomingEnd` | Crowd Arm Homing End | Arm homing off |  |
| `Crowd_ArmHomingStart` | Crowd Arm Homing Start | Arm homing on | **Arm** (int)<br>**XZ Rate** (int): XZ Homing Percentage (0-100)<br>**Y Rate** (int): Y Homing Percentage (0-100) |
| `Crowd_HomingEnd` | Crowd Homing End | Stop turning body parts to face target |  |
| `Crowd_HomingStart` | Crowd Homing Start | Start turning body parts to face target | **Part** (int): Affected body part(s) |
| `Crowd_PlayFaceAct` | Crowd Play Face Act | Face parts | **Act** (int): Face Anim Act<br>**Custom FadeIn Frames** (int): Override default fadein frames (60fps) |
| `Crowd_PropAttach` | Crowd Prop Attach | Attach prop to character bone (TODO: AttachPropTo convert) | **Attach Bone** (int): ID of bone to attach to (TODO: AttachPropTo/bone name) |
| `Crowd_RootAdjustType` | Crowd Root Adjust Type | Adjust root offset type | **Adjust Type** (int)<br>**FadeIn Frames** (int) |
| `Crowd_SetVisible` | Crowd Set Visible | Show or hide crowd object | **Visible** (bool) |
| `Crowd_StateBoring` | Crowd State - Boring | Set Boring State |  |
| `Crowd_StateFence` | Crowd State - Fence | Set Fence State |  |
| `Crowd_StateHighTouch` | Crowd State - HighTouch | Set HighTouch State |  |
| `Crowd_StateNormal` | Crowd State - Normal | Set Normal State | **Pose** (int) |
| `Crowd_StateUseObject` | Crowd State - Use Object | Set Use Object State | **Stand** (bool)<br>**Object Type** (int) |

### VFX (13)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `AttachVFX` | [Orion] Attach VFX | Trigger and attach one-shot VFX - Orion only | **VFX name** (stringhash): Particle fx name - From OrionRootTable<br>**Bone** (stringhash): Name of the bone to attach to.<br>**Drop Off** (bool): Drop in the world after the first frame.<br>**Offset X** (float): Translation X offset from bone.<br>**Offset Y** (float): Translation Y offset from bone.<br>**Offset Z** (float): Translation Z offset from bone.<br>**Rotate X** (float): Rotate X offset from bone.<br>**Rotate Y** (float): Rotate Y offset from bone.<br>**Rotate Z** (float): Rotate Z offset from bone. |
| `AttachVFXWindow` | [Orion] Attach VFX Window | Trigger and attach looping VFX - Orion only |  |
| `EffectGroupBone` | EffectGroupBone | TBD | **Slot** (int): TBD<br>**EffectGroup** (int): TBD<br>**Bone** (int): 255=Kill, 254=Vanish<br>**Target Bone** (stringhash)<br>**PosX** (float): TBD<br>**PosY** (float): TBD<br>**PosZ** (float): TBD<br>**RotX** (float): TBD<br>**RotY** (float): TBD<br>**RotZ** (float): TBD |
| `EffectGroupStrikeReaction` | EffectGroupStrikeReaction | TBD | **Slot** (int): TBD<br>**Bone** (int): 255=Kill, 254=Vanish |
| `EndAttachVFX` | [Orion] End VFX Window | End looping VFX - Orion only | **Kill Particles** (bool): Instantly kill particles from the emitter. |
| `PARTICLE2` | ParticleBone | TBD | **Slot** (int): TBD<br>**Particle** (int): TBD<br>**Bone** (int): 255=Kill, 254=Vanish |
| `Particle3` | ParticleWorld | TBD | **Slot** (int): TBD<br>**Particle** (int): TBD<br>**Bone** (int): 255=Kill, 254=Vanish<br>**PosX** (float): TBD<br>**PosY** (float): TBD<br>**PosZ** (float): TBD<br>**PosW** (float): TBD |
| `ParticleBoneAttach` | Particle Bone Attach | 2K24 Particle Bone Attachment | **Command** (int): Particle Command<br>**Slot** (int): Particle Effect Slot<br>**Particle ID** (int): Particle Effect ID (TODO: enum/name)<br>**Source Bone** (stringhash): Effect Origin Bone<br>**Target Bone** (stringhash): Effect Target Bone<br>**To Target XZ Orientation** (bool): Use XZ displacement from source to target bone for effect origin orientation. Requires a valid target bone. |
| `ParticleCP` | ParticleAttachPoint | TBD | **Slot** (int): TBD<br>**Particle** (int): TBD<br>**Point** (int): 65335=Kill |
| `ParticleCameraAttach` | Particle Camera Attach | Attach a particle effect to the camera | **Command** (int): Particle Command<br>**Slot** (int): Particle Effect Slot<br>**Particle ID** (int): Particle ID |
| `ParticleOnSyncedWeapon` | ParticleOnSyncedWeapon | Play a particle effect on a character's synced weapon | **Slot** (int): TBD<br>**Particle** (int): TBD<br>**Bone** (int): 255=Kill, 254=Vanish |
| `RibbonStart` | Ribbon Start | Starts a ribbon | **SettingNo** (int): SettingNo<br>**TopBone** (int): Part to attach<br>**BottomBone** (int): Part to attach |
| `StartAttachVFX` | [Orion] Start VFX Window | Trigger and attach looping VFX - Orion only | **VFX name** (stringhash): Particle fx name - From OrionRootTable<br>**Bone** (stringhash): Name of the bone to attach to.<br>**Drop Off** (bool): Drop in the world after the first frame.<br>**Offset X** (float): Translation X offset from bone.<br>**Offset Y** (float): Translation Y offset from bone.<br>**Offset Z** (float): Translation Z offset from bone.<br>**Rotate X** (float): Rotate X offset from bone.<br>**Rotate Y** (float): Rotate Y offset from bone.<br>**Rotate Z** (float): Rotate Z offset from bone. |

### Combo (12)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `ComboAbortEnd` | ComboAbortEnd |  |  |
| `ComboAbortStart` | ComboAbortStart |  |  |
| `ComboAbortWindow` | ComboAbortWindow |  |  |
| `ComboBranch` | ComboBranch |  |  |
| `ComboEnd` | ComboEnd |  |  |
| `ComboStart` | ComboStart |  |  |
| `ComboStartFrame` | ComboStartFrame | This start frame will be used when this move is performed during a combo |  |
| `ComboWindow` | ComboWindow |  |  |
| `GrappleComboBranch` | GrappleComboBranch |  | **Input** (enum): Button press to trigger the combo |
| `GrappleCombo_End` | GrappleCombo_End |  |  |
| `GrappleCombo_Start` | GrappleCombo_Start |  | **Input** (enum): Button press to trigger the combo<br>**Act** (int): Act number to jump to<br>**Sub** (int): Sub-act number<br>**Custom Animation** (stringhash): State name used for Custom Expression option |
| `GrappleCombo_Window` | GrappleCombo_Window |  |  |

### Global_ArenaMovie (12)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `ArenaMovie` | ArenaMovie | Cutscene.ArenaMovie : Set Arena Movies |  |
| `ArenaMovieByCastIndex` | ArenaMovieByCastIndex | Cutscene.ArenaMovieByCastIndex : Play ArenaMovie of cast member |  |
| `ArenaMovieByCastIndex_Start` | ArenaMovieByCastIndex_Start | Cutscene.ArenaMovieByCastIndex Start :  Play ArenaMovie of cast member | **CastIndex** (int): Cast Index<br>**DontStopOnEndFrame** (bool): Don't stop on end frame<br>**Package Type** (enum): Primary/Secondary |
| `ArenaMovieByCastIndex_Stop` | ArenaMovieByCastIndex_Stop | Cutscene.ArenaMovieByCastIndex Stop |  |
| `ArenaMovieByRosterID` | ArenaMovieByRosterID | Cutscene.ArenaMovieByRosterID : Play ArenaMovie of specific roster ID |  |
| `ArenaMovieByRosterID_Start` | ArenaMovieByRosterID_Start | Cutscene.ArenaMovieByRosterID Start :  Play ArenaMovie of roster ID | **RosterID** (int): Roster ID<br>**DontStopOnEndFrame** (bool): Don't stop on end frame<br>**Package Type** (enum): Primary/Secondary |
| `ArenaMovieByRosterID_Stop` | ArenaMovieByRosterID_Stop | Cutscene.ArenaMovieByRosterID Stop |  |
| `ArenaMovieByTeam` | ArenaMovieByTeam | Cutscene.ArenaMovieByTeam : Play ArenaMovie movie for current team |  |
| `ArenaMovieByTeam_Start` | ArenaMovieByTeam_Start | Cutscene.ArenaMovieByTeam Start :  Play ArenaMovie movie for current team | **DontStopOnEndFrame** (bool): Don't stop on end frame<br>**Package Type** (enum): Primary/Secondary |
| `ArenaMovieByTeam_Stop` | ArenaMovieByTeam_Stop | Cutscene.ArenaMovieByTeam Stop |  |
| `ArenaMovie_Start` | ArenaMovie_Start | Cutscene.ArenaMovie Start :  Set Arena Movies using movie number | **Minitron** (int): Minitron movie number<br>**Header** (int): Header movie number<br>**Banner** (int): Banner movie number<br>**Apron** (int): Apron movie number<br>**Barricade** (int): Barricade movie number<br>**Async** (int): Async Loading |
| `ArenaMovie_Stop` | ArenaMovie_Stop | Cutscene.ArenaMovie Stop |  |

### Homing (12)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `BodyHomingEnd` | Body Homing End | Stop Rotating Body toward target |  |
| `BodyHomingStart` | Body Homing Start | Start Rotating Body toward target |  |
| `BodyHoming_Window` | BodyHoming Window | Define window in anim where body homing is allowed |  |
| `EndHoming` | End Homing | Finish aligning the character |  |
| `Homing_Window` | Homing Window | Align the character to another |  |
| `NeckHomingEnd` | Neck Homing End | Stop Rotating Neck toward target |  |
| `NeckHomingStart` | Neck Homing Start | Start Rotating Neck toward target | **Disable** (bool): Is Body Homing Disabled For this anim |
| `NeckHoming_Window` | NeckHoming Window | Define window in anim where Neck homing is allowed |  |
| `PreventHomingEnd` | Prevent Homing End |  |  |
| `PreventHomingStart` | Prevent Homing Start |  | **Aerial Only** (bool): Does this only prevent aerial homing?<br>**Home to Last Target** (bool): Should any in progress homing continue to the last valid target location?<br>**Home to Ground** (bool): Should any in progress homing be updated to home to the ground height? |
| `PreventHoming_Window` | Prevent Homing Window | Disable homing against this chaarcter |  |
| `StartHoming` | Start Homing | Starts aligning the character to another with gameplay rules | **Homing Type** (enum): Ground or airborne homing<br>**Docking Style** (int): Type of Docking to apply when Homing<br>**Target** (int): Target position to dock to<br>**TargetPose** (int): The pose the target must be in in order to home to<br>**TargetPosition** (int): The position the target must be in in order to home to<br>**Bone** (int): Joint to align<br>**Target Bone** (int): Joint to dock to on Opponent, none for root position<br>**Max Distance** (int): Maximum distance to translate, -1 for move default<br>**Max Angle** (int): Maximum angle to rotate to face target, -1 for move default<br>**Max CW Rotation** (int): Maximum degrees the homing can rotate the attacker Clock Wise, -1 for no limit<br>**Max CCW Rotation** (int): Maximum degrees the homing can rotate the attacker Counter Clock Wise, -1 for no limit<br>**Min Distance** (int): Minimum distance the target must be to home to, -1 for no limit<br>**To Nearest** (int): Snap to closest angle<br>**Aim Offset** (float): Degrees to offset aim type docking<br>**Backwards Translation Limit** (float): Maximum backwards translation, -1 for default<br>**Upwards Translation Limit** (float): Maximum extra upwards translation, -1 for default<br>**Ease In** (bool)<br>**Ease Out** (bool) |

### States (12)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `ApproachOfferReady` | Approach Offer Ready |  |  |
| `Cheap_Shot_Branch` | Cheap Shot Branch | Denotes when we will branch to perform the cheap shot | **Identifier** (stringhash): String to help identify the cheap shot branch |
| `Cheap_Shot_Branch_Marker` | Cheap Shot Branch Marker | Denotes where we will branch to when performing the cheap shot |  |
| `Cheap_Shot_End` | Cheap Shot End | Clears flag that we can not perform a cheap shot action |  |
| `Cheap_Shot_Start` | Cheap Shot Start | Signals that we are now able to perform a cheap shot action | **Identifier** (stringhash): String to help identify the cheap shot branch |
| `Cheap_Shot_Window` | Cheap Shot Window | Marks the duration of time where cheap shots are allowed |  |
| `Distracted_End` | Distracted End | Clears the character as distracted |  |
| `Distracted_Start` | Distracted Start | Marks the character as distracted |  |
| `Distracted_Window` | Distracted Window | Marks the area where the character will be distracted for |  |
| `Spectator_Reaction_End` | Spectator Reaction End | Clears the reaction from the Spectators |  |
| `Spectator_Reaction_Start` | Spectator Reaction Start | Signals the Spectators to react in a particular way if able | **ReactionType** (int): The type of reaction. Enum value specified in Gameplay/MatchTypes/Underground/UndergroundCommon |
| `Spectator_Reaction_Window` | Spectator Reaction Window | Marks the duration of time where Spectators will react in the specified way |  |

### Gimmicks (10)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `GimmickColorFilter` | GimmickColorFilter | Apply a Color Filter Effect through the Gimmicks system |  |
| `GimmickColorFilter_Start` | GimmickColorFilter_Start | Apply a Color Filter Effect through the Gimmicks system | **BlendType** (int): Blend Type : 0=standard, 1=add, 3=multiply...<br>**R** (int): Red<br>**G** (int): Green<br>**B** (int): Blue<br>**A** (int): Alpha<br>**Flag** (int): Fade flags : 0 blink on, 1 blink off, 2 fade in, 3 fadeout, 4 fixed |
| `GimmickColorFilter_Stop` | GimmickColorFilter_Stop | GimmickColorFilter Stop |  |
| `GimmickVfx` | Gimmick Vfx | Use Gimmick Particle Emitter |  |
| `GimmickVfx_Start` | GimmickVfx_Start | Start Gimmick Particle Emitter | **Particle No** (int): Particle ID from JTable<br>**Death On End Flag** (bool): Death on End flag<br>**VIB** (int): VIB<br>**Slope Flag** (bool): Use Slope Flag<br>**Depth Test** (bool): Use Depth Test Flag<br>**Depth Offset** (int): Depth Offset<br>**World Position X** (float): World Position X<br>**World Position Y** (float): World Position Y<br>**World Position Z** (float): World Position Z<br>**Rotation X** (float): Euler Rotation X<br>**Rotation Y** (float): Euler Rotation Y<br>**Rotation Z** (float): Euler Rotation Z<br>**ElapsedFrames** (int): Elapsed Frames for particle offset |
| `GimmickVfx_Stop` | GimmickVfx_Stop | Stop Gimmick Particle Emitter |  |
| `PyroSfx` | Pyro SFX | Play a sound associated to Gimmick Pyro | **Wwise Event** (string): Wwise Audio Event<br>**Exclude From CAE** (bool): Ignore this audio effect when adding VFX to the Timeline in CAE |
| `PyroStandGeometry` | VFX Pyro Stand Geometry | Create a Pyro Stand using a popcorn particle. Will be loaded and retimed dynamically |  |
| `PyroStandGeometry_Start` | VFX Pyro Stand Geometry Start | Create a Pyro Stand using a popcorn particle. Will be loaded and retimed dynamically | **Geometry Popcorn Path** (string): Full File path of .pkfx file relative to Assets/<br>**Position X** (float): Vfx World Position X (10cm)<br>**Position Y** (float): Vfx World Position Y (10cm)<br>**Position Z** (float): Vfx World Position Z (10cm)<br>**Rotation X** (float): Vfx Rotation Pitch (degrees)<br>**Rotation Y** (float): Vfx Rotation Yaw (degrees)<br>**Rotation Z** (float): Vfx Rotation Roll (degrees)<br>**Slope Flag** (bool): Is Position Relative to Stage and Slope height |
| `PyroStandGeometry_Stop` | PyroStandGeometry_Stop | VFX Pyro Stand Geometry |  |

### Attack (9)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `Attack` | Attack | Event to Apply Damage | **Type** (enum): Enable attack collision spheres or apply damage directly?<br>**Damage Body Part** (enum): Part of body that wrestler should sell as being hurt<br>**Core Hp** (int): Core HP Damage Amount<br>**Head Damage** (int): Head Damage Amount<br>**Body Damage** (int): Body Damage Amount<br>**Arm Damage** (int): Arm Damage Amount<br>**Leg Damage** (int): Leg Damage Amount<br>**Shock Damage** (int): Shock Damage Amount<br>**Arm Power** (bool): Arm Power<br>**Leg Power** (bool): Leg Power<br>**Grapple Power** (bool): Grapple Power<br>**Rush Power** (bool): Rush Power<br>**Power Submission** (bool): Power Submission<br>**Technical Submission** (bool): Technical Submission<br>**Rope Attack** (bool): Rope<br>**Environmental Interaction** (bool): Environmental<br>**Weapon** (bool): Weapon<br>**Springboard** (bool): Springboard<br>**Can Break Table** (bool): Attack can cause table to break if contacted<br>**Hit Descriptor** (stringhash): One shot desciptor to apply on damage<br>**Blood Chance** (int): Percentage chance that blood should trigger.  Traditional amount for normal blood usage is 2 percent<br>**Blood Origin** (enum): Part of body that should bleed<br>**Suppress Weapon Damage** (bool): Attack that might want the weapon associated with it to suppress its dmg<br>**Can Damage LED** (bool): Attack that can possibly damage the LEDs in the environment |
| `AttackOff` | Attack Off | End the attack window |  |
| `AttackOn` | Attack On | Enables the attack volumes so a move can hit a target | **Head Volume** (bool): Should this attack window enable the collision for the attackers head<br>**Torso Volume** (bool): Should this attack window enable the collision for the attackers torso<br>**Left Arm Volume** (bool): Should this attack window enable the collision for the attackers left arm<br>**Right Arm Volume** (bool): Should this attack window enable the collision for the attackers right arm<br>**Left Leg Volume** (bool): Should this attack window enable the collision for the attackers left leg<br>**Right Leg Volume** (bool): Should this attack window enable the collision for the attackers right leg<br>**Head/Prop Volume Size** (int): Should this attack window change the collision size for the attackers head, or all collision sizes when used with a prop<br>**Torso Volume Size** (int): Should this attack window change the collision size for the attackers torso<br>**Left Arm Volume Size** (int): Should this attack window change the collision size for the attackers left arm<br>**Right Arm Volume Size** (int): Should this attack window change the collision size for the attackers right arm<br>**Left Leg Volume Size** (int): Should this attack window change the collision size for the attackers left leg<br>**Right Leg Volume Size** (int): Should this attack window change the collision size for the attackers right leg<br>**Ignore Sync Char** (bool): Should this attack window only register against a non-sync'd opponent<br>**Unblockable** (bool): Should this attack window register against a blocking opponent<br>**Target Only** (bool): Should this attack window only register against the current target<br>**TargetPose** (int): The pose the target must be in in order to home to<br>**Suppress Weapon Damage** (bool): Attack that might want the weapon associated with it to suppress its dmg |
| `AttackUpdate` | Attack Volume Update | Updates the current attack window with new data | **Head Volume** (bool): Should this attack window enable the collision for the attackers head<br>**Torso Volume** (bool): Should this attack window enable the collision for the attackers torso<br>**Left Arm Volume** (bool): Should this attack window enable the collision for the attackers left Arm<br>**Right Arm Volume** (bool): Should this attack window enable the collision for the attackers right Arm<br>**Left Leg Volume** (bool): Should this attack window enable the collision for the attackers left leg<br>**Right Leg Volume** (bool): Should this attack window enable the collision for the attackers right leg<br>**Head/Prop Volume Size** (int): Should this attack window change the collision size for the attackers head, or all collision sizes when used with a prop<br>**Torso Volume Size** (int): Should this attack window change the collision size for the attackers torso<br>**Left Arm Volume Size** (int): Should this attack window change the collision size for the attackers left arm<br>**Right Arm Volume Size** (int): Should this attack window change the collision size for the attackers right arm<br>**Left Leg Volume Size** (int): Should this attack window change the collision size for the attackers left leg<br>**Right Leg Volume Size** (int): Should this attack window change the collision size for the attackers right leg<br>**Ignore Sync Char** (bool): Should this attack window only register against a non-sync'd opponent<br>**Unblockable** (bool): Should this attack window register against a blocking opponent<br>**Target Only** (bool): Should this attack window only register against the current target<br>**Disable Sync** (bool): Should this attack window not trigger the sync motion<br>**TargetPose** (int): The pose the target must be in in order to home to |
| `Attack_Window` | Attack Volume Window | Allow the move to connect against another character |  |
| `Blood` | Blood | Event to create Blood | **Blood Origin** (enum): Part of body that should bleed<br>**Blood Target** (enum): Character who should be receiving the blood<br>**Blood Chance** (int): Base Blood trigger chance |
| `EnvironmentalEffect` | Environmental Effect | Trigger an environmental effect | **Effect Type** (enum): What type of environmental effect will be triggered<br>**Effect Level** (stringhash): How big of an effect should be applied |
| `SetScriptedMoveFinalDamage` | Set Scripted Move Final Damage | Indicates this animation as the final one to inflict damage for a Scripted Move |  |
| `ShowPain` | ShowPain | Character is Displaying a in-pain animation | **Act Injured** (bool): Enable/Disable acting injured |

### JumpAct (9)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `EndJA` | JumpAct at End (EndJA) | Jump to a new animation at the end - compatibility only | **Act** (int): Act number to jump to<br>**Sub** (int): Sub-act number<br>**Track** (int): Track to jump to<br>**Frame** (int): (optional) Frame number to jump to<br>**Mirror** (int): Mirror next animation<br>**Constraint** (int): Constraint retention type 0: Complies with previous specifications 1: Release 2: Holding<br>**AttrNo** (enum): Type of Jump Action to take - enumeration |
| `GOTO` | GOTO | Loop back to LA frame |  |
| `GOTO2` | GOTO2 | Loop back to LA frame | **Postion Loop** (int): TBD<br>**Body Frame** (int): TBD<br>**Body Type** (int): TBD |
| `GOTO_LOOP` | GOTO_LOOP | Loop back to LA frame |  |
| `JA` | JA | Jump to Act | **Act** (int): Act |
| `JAS` | JAS | Jump to Act+Sub | **Act** (int): Act<br>**Sub** (int): Sub |
| `JAST` | JAST | Jump to Act, Sub, Track | **Act** (int): Act<br>**Sub** (int): Sub<br>**Track** (int): Track |
| `JN` | JN | UNKNOWN |  |
| `LA` | Loop Start (LA) | Set frame to loop back to |  |

### LookAt (9)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `DisableEyeLookAt` | Disable Eye LookAt | Disable Eye LookAt modifier | **FadeOut Frames** (int): FadeOutFrames |
| `DisableEyeLookAtWindow` | Disable Eye LookAt Window | Prevent Eye LookAt |  |
| `DisableLookAt` | Disable LookAt | Prevent procedural head LookAt. | **FadeOut Frames** (int): FadeOutFrames |
| `DisableLookAtWindow` | Disable LookAt Window | Prevent procedural head LookAt. |  |
| `EnableEyeLookAt` | Enable Eye LookAt | Enables Eye LookAt modifier | **FadeIn Frames** (int): FadeInFrames |
| `EnableLookAt` | Enable LookAt | Re-allow LookAt. | **FadeIn Frames** (int): FadeInFrames |
| `LookAt` | LookAt Window | Look at specified target |  |
| `LookAtEnd` | LookAt End | Return to system defined LookAt | **Interpolation Rate** (float): Percentage of current to target rotation interpolated per 60fps frame |
| `LookAtStart` | LookAt Start | Define LookAt target and parameters | **Target** (enum): Look target<br>**Bone** (stringhash): Bone to look at (character Targets only)<br>**Look At Prop** (bool): Look at prop associated with Target<br>**Head Yaw Influence** (float): Maximum allowed head yaw rate of target delta [0.0 - 1.0]<br>**Head Pitch Influence** (float): Maximum allowed head pitch rate of target delta [0.0 - 1.0]<br>**Body Yaw Influence** (float): Maximum allowed body yaw rate of target delta [0.0 - 1.0]<br>**Body Pitch Influence** (float): Maximum allowed body pitch rate of target delta [0.0 - 1.0]<br>**Interpolation Rate** (float): Percentage of current to target rotation interpolated per 60fps frame |

### Audio (8)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `AudioEvent` | Event | Play Audio Event | **SFX Event Process Type** (enum): A Yukes Event Audio Type<br>**GameObj** (int): Yukes Audio Game Object<br>**Group** (int): Yukes group value corresponding to selected type<br>**Value** (int): Yukes Value corresponding to selected Type |
| `AudioSFX` | SFX | Play SFX | **SFX Process Type** (enum): A Yukes Audio Type<br>**SFX** (string): Wwise Audio Event<br>**Option** (int): Yukes Audio Event Option, appears to be unused |
| `AudioSpecific` | Specific | Set Specific Damage Sound | **Specific Type** (enum): A Yukes Specific Type<br>**SubType** (int): Type of Specific Animation<br>**SFX** (string): Wwise Audio Event |
| `AudioSpecificEnd` | SpecificReset | Disable Specific Damage Sound |  |
| `COM_BRAWL_START` | COM_BRAWL_START | Play COM_BRAWL_START Dialouge | **GameObj** (int): Yukes Audio Game Object<br>**Gen** (int): Gen<br>**Primary** (int): Primary<br>**Support** (int): Support<br>**Guest** (int): Guest<br>**CurrentLocation** (int): CurrentLocation<br>**Gender** (int): Gender |
| `PropSFX` | PropSFX | PropSFX | **SFX Type** (enum): SFX Type<br>**Async** (bool): Doesn't play immediately, overrides damage event |
| `SSVO_ENT_VIC` | SSVO_ENT_VIC | Play SSVO_ENT_VIC Dialouge | **GameObj** (int): Yukes Audio Game Object<br>**Version Type** (enum): Version Type<br>**SSVO Version** (int): SSVO Version<br>**Sequence Type** (enum): Sequence Type<br>**Sequence** (int): SSVO Sequence<br>**Persona1 Type** (enum): Persona1 Type<br>**Persona1** (int): Persona1<br>**Persona2 Type** (enum): Persona2 Type<br>**Persona2** (int): Persona2<br>**Persona3 Type** (enum): Persona3 Type<br>**Persona3** (int): Persona3<br>**Persona4 Type** (enum): Persona4 Type<br>**Persona4** (int): Persona4 |
| `SSVO_MOVE_TAUNT` | SSVO_MOVE_TAUNT | Play SSVO_MOVE_TAUNT Dialouge | **GameObj** (int): Yukes Audio Game Object<br>**Version Type** (enum): Version Type<br>**SSVO Version** (int): SSVO Version<br>**Persona Type** (enum): Persona Type<br>**Persona** (int): Persona<br>**Move Name Type** (enum): Move Name Type<br>**Move Name** (int): Move Name |

### DCS (8)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `DCSCameraState` | DCS Camera State | Trigger a camera change within the active timeline (DCS only) | **Camera** (string): Type of camera to trigger<br>**Location** (string): Location of the camera |
| `DCSListenerApplyDescriptor` | DCS Listener Apply Descriptor | Set a descriptor on another character in the dynamic cutscene | **Roster ID** (int): Roster ID for the listener<br>**Descriptor** (stringhash): Descriptor to set on the listener |
| `DCSListenerRemoveDescriptor` | DCS Listener Remove Descriptor | Remove a descriptor from another character in the dynamic cutscene | **Roster ID** (int): Roster ID for the listener<br>**Descriptor** (stringhash): Descriptor to remove from the listener |
| `DCSListenerState` | DCS Listener State | Trigger a gesture overlay animation on another character in the dynamic cutscene | **Character Index** (int): Character index of the listener<br>**Gesture** (stringhash): Name of gesture to play. Use Custom to enter a custom gesture<br>**Custom Gesture** (stringhash): Exact name of gesture animation to play. (Use Custom for the Gesture to use this) |
| `DCSSetTarget` | DCS Set Target | Change target character index (valid in DCS only) | **Target Index** (int): Character index to target |
| `PlayGesture` | Play Gesture | Plays a Gesture overlay. | **Gesture** (stringhash): Name of gesture to play. Use Custom to enter a custom gesture<br>**Custom Gesture** (stringhash): Exact name of gesture animation to play. (Use Custom for the Gesture to use this)<br>**Fade-In Frames** (int): Fade in frame numbers<br>**Speed** (float): Speed multiplier to speed up or slow down playback rate<br>**Strength** (float): Strength multiplier to influence the overall weight of an animation<br>**AutoLoop** (bool): If true, overlay is automatically restarted  when it reaches its fadeout event |
| `SetStoryFlag` | Set Story Flag | Set Orion story flag | **Flag Name** (string): Name of Story Flag to set |
| `StopGesture` | Stop Gesture | Stops a Gesture or Gesture layer. | **Gesture** (stringhash): Name of gesture to stop. Use Custom to enter a custom gesture<br>**Custom Gesture** (stringhash): Exact name of gesture animation to play. (Use Custom for the Gesture to use this)<br>**LayerName** (stringhash): Gesture layer to stop<br>**FadeOutFrames** (int): Fade out frame numbers |

### LinkTo (8)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `DisableLinkToAutoConstraint_Begin` | Disable LinkTo AutoConstraint Begin | Disable LinkTo Autoconstraint on hand attachments | **Hand** (enum): Which hand to disable |
| `DisableLinkToAutoConstraint_End` | Disable LinkTo AutoConstraint End | Disable LinkTo Autoconstraint on hand attachments |  |
| `DisableLinkToAutoConstraint_Window` | Disable LinkTo AutoConstraint Window | Disable LinkTo Autoconstraint on hand attachments |  |
| `LinkTo` | LinkTo | Constrain prop to character | **Cast Number** (int): Character cast number<br>**Blend Frames** (int): Number of fade-in frames<br>**Joint 1** (int): 1st joint to attach to<br>**Joint 2** (int): 2nd joint to attach to<br>**Attach Point 1** (int): 1st Attach point on prop<br>**Attach Point 2** (int): 2nd Attach point on prop |
| `PropIKBegin` | Prop IK Begin | IK character effector to this prop in authored model space | **Cast Number** (int): Cutscene character cast number<br>**Blend Frames** (int): Number of fade-in frames (60fps)<br>**Joint** (stringhash): IK Joint<br>**Prop AP** (int): Attach point on prop<br>**Prop Base Joint** (stringhash): The character bone that the prop base bone is attached to |
| `PropIKEnd` | Prop IK End | Turn off Prop IK | **FadeOut Frames** (int): Number of fade-out frames (60fps) |
| `PropIK_Window` | Prop IK Window | IK character effector to this prop in authored model space |  |
| `SetBeltDynamics` | SetBeltDynamics | Set shoulder belt dynamics preset | **Preset** (enum): Dynamics preset (0-n) |

### SyncEvent (7)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `AtkEnd_Sync` | Attack End Sync | Marks end of attack window for anim blending |  |
| `AtkStart_Sync` | Attack Start Sync | Marks start of attack window for anim blending |  |
| `BlendSync` | Blend Sync | Synchronize clip timing within blend |  |
| `LeftFoot` | Left Foot Step | Marks left foot step |  |
| `Prone` | Prone | Marks flat on stomach |  |
| `RightFoot` | Right Foot Step | Marks right foot step |  |
| `Supine` | Supine | Marks flat on back |  |

### Cons (6)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `CONS_OFF` | Cons_Off | Turn off Constraint | **Attach Point** (int): Attach point to detach<br>**Blend Frames** (int): Number of fade-in frames<br>**Body Size** (int): Character size matchup |
| `CONS_OFF_OFFSET` | Cons_Off_Offset | Turn off Constraint | **Attach Point** (int): Attach point to detach<br>**Blend Frames** (int): Number of fade-in frames<br>**Body Size** (int): Character size matchup |
| `CONS_ON` | Cons_On | Turn on Constraint | **Part** (int): Part to attach<br>**Self Attach Point** (int): Attach point self<br>**Opponent Attach Point** (int): Attach point on opponent<br>**Blend Frames** (int): Number of fade-in frames<br>**Cast Number** (int): Character cast number. -1 = self<br>**Body Size** (int): Character size matchup |
| `CONS_ON_OFFSET` | Cons_On_Offset | Turn on Constraint with world offset | **Part** (int): Part to attach<br>**Self Attach Point** (int): Attach point self<br>**Opponent Attach Point** (int): Attach point on opponent<br>**Offset X** (float): World offset in cm (x-axis)<br>**Offset Y** (float): World offset in cm (y-axis)<br>**Offset Z** (float): World offset in cm (z-axis)<br>**Blend Frames** (int): Number of fade-in frames<br>**Cast Number** (int): Character cast number. -1 = self<br>**Body Size** (int): Character size matchup |
| `Cons_Offset_Window` | CONS Offset Window | Constrain a body part with world offset |  |
| `Cons_Window` | CONS Window | Constrain a body part |  |

### Constraint (6)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `ConstraintEnd` | Constraint End | Turn off constraint | **Blend Frames** (int): Number of fade-out frames<br>**Ease In** (bool): Ease blend in<br>**Ease Out** (bool): Ease blend out |
| `ConstraintStart` | Constraint Start | Constraint window combining CONS, FBCons and more | **Body Part** (int): Part to attach<br>**Scale To** (enum): Target to scale motion<br>**Target Part** (int): Target attach part<br>**Offset Scale** (int)<br>**Attach** (bool): Create a physics attachment between specified APs<br>**Attach Blend Frames** (int): Number of fade-in frames (60fps)<br>**Self AP** (int): Part AP to attach, -1 will find nearest<br>**Target AP** (int): Target Part AP to attach to, -1 will find nearest<br>**Pull** (int): Pull Rate, if IK can't reach target, will move hips to complete alignment (0-100 weight)<br>**Blend Frames** (int): Number of fade-in frames<br>**Body Size** (int): Validate size relationship between self and target. If no target compare self to standard.<br>**Ease In** (bool): Ease blend in<br>**Ease Out** (bool): Ease blend out |
| `ConstraintWindow` | Constraint Window | todo |  |
| `DisableConstraintEnd` | Disable Constraint End | Temporarily mask out all constraint effects | **Blend Frames** (int): Number of blend-in frames (60fps)<br>**Ease In** (bool): Ease-in blend<br>**Ease Out** (bool): Ease-out blend |
| `DisableConstraintStart` | Disable Constraint Start | Temporarily mask out all constraint effects | **Body Part** (int): Part to disable<br>**Blend Frames** (int): Number of blend-in frames (60fps)<br>**Ease In** (bool): Ease-in blend<br>**Ease Out** (bool): Ease-out blend<br>**Body Size** (int): Validate size relationship between self and target. If no target compare self to standard. |
| `DisableConstraintWindow` | Disable Constraint Window | Temporarily mask out all constraint effects |  |

### Global_Audience (6)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `AudienceBoards` | AudienceBoards | Cutscene.AudienceBoards : Audience Boards |  |
| `AudienceBoards_Start` | AudienceBoards_Start | Cutscene.AudienceBoards Start :  Audience Boards | **UseCrowd** (bool): Use Crowd |
| `AudienceBoards_Stop` | AudienceBoards_Stop | Cutscene.AudienceBoards Stop |  |
| `CrowdEvent` | CrowdEvent - Deprecated | Cutscene.CrowdEvent : Crowd Event - Deprecated for Director events |  |
| `CrowdEvent_Start` | CrowdEvent_Start | Cutscene.CrowdEvent Start : Crowd Event - Deprecated for Director events | **EventID** (int): Event ID |
| `CrowdEvent_Stop` | CrowdEvent_Stop | Cutscene.CrowdEvent Stop |  |

### Pin (6)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `MakePinMiniGame` | Make Pin MiniGame |  |  |
| `PinBranchEnd` | Pin Branch End |  |  |
| `PinBranchStart` | Pin Branch Start |  | **Transition State** (stringhash): The target state you want to go to<br>**Act number** (int): Act number to branch to<br>**Sub number** (int): Sub number to branch to |
| `PinBranch_Window` | Pin Branch Window | Branch to given pin transition at window end if input is given during the window |  |
| `RefNoticesPin` | Ref Notices Pin |  |  |
| `SetPinType` | Set Pin Type | The type of pin, used for all subsequent pin motion selections during this pin sequence | **Pin Type** (stringhash): The pin type<br>**Mirror** (bool): Should the subsequent pin motions be mirrored? |

### Weapon (6)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `ClearWeaponBreakInfo` | Clear Weapon Break Info | Clear weapon break info |  |
| `SetWeaponBreakInfo` | Set Weapon Break Info | Set weapon break info for this animation | **Close** (bool): One leg of the table is folded<br>**NoBreak** (bool): Cannot be broken<br>**Down** (bool): Special handling for comeback / peoples moves<br>**Head** (bool): Head contact can cause break<br>**Body** (bool): Body contact can cause break<br>**L Hand** (bool): Left Hand contact can cause break<br>**R Hand** (bool): Right Hand contact can cause break<br>**L Foot** (bool): Left Foot contact can cause break<br>**R Foot** (bool): Right Foot contact can cause break |
| `SetWeaponBroken` | SetWeaponBroken | TBD | **ImmediateDelete** (bool): true immediately deletes, false sets the weapon broken flag<br>**DeleteFrameDelay** (int): Frame Delay when immediately deleting a weapon without setting broken flag |
| `WeaponBreakOkEnd` | Disable Weapon Break | close window allowing breaking of weapons |  |
| `WeaponBreakOkStart` | Enable Weapon Break | Open window to allow breaking of weapons (ex: table) |  |
| `WeaponBreakOk_Window` | WeaponBreakOk | Define window in anim where weapon break is allowed |  |

### Docking (5)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `Docking1_Window` | Docking Window | Align the character by the end of the window |  |
| `EndDock` | End Docking | Finish aligning the character |  |
| `ReleaseDock` | Release Docking | Continue to hold the docking until Released by this event |  |
| `SnapDock` | Snap Docking | Dock a character instantly on the same frame | **Type** (int): Type of Docking to apply<br>**Target** (int): Target position to dock to<br>**Facing** (int): Facing direction for the docking position<br>**Bone** (int): Joint to align<br>**Target Bone** (int): Joint to dock to on Opponent<br>**Dock Frames** (int): Number of frames for the snap dock to take - For moves with varying start times<br>**Mirror** (bool): Target dependent mirroring.<br>**To Nearest** (int): Snap to closest angle<br>**Aim Offset** (float): Degrees to offset aim type docking<br>**Ease In** (bool)<br>**Ease Out** (bool) |
| `StartDock` | Start Docking | Starts aligning the character's Dock bone to the provided position | **Type** (int): Type of Docking to apply<br>**Target** (int): Target position to dock to<br>**Facing** (int): Facing direction for the docking position<br>**Bone** (int): Joint to align<br>**Target Bone** (int): Joint to dock to on Opponent<br>**System Offset Rot Y** (float)<br>**Mirror** (bool): Target dependent mirroring.<br>**To Nearest** (int): Snap to closest angle<br>**Aim Offset** (float): Degrees to offset aim type docking<br>**Ease In** (bool)<br>**Ease Out** (bool) |

### SyncMotionBreak (5)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `SyncMotionBreakAssignCast` | Setup SyncMotionBreak Cast | Assign the CastID for the synced motion | **CastID** (int): Which member of synced motion is this |
| `SyncMotionBreakBegin` | Start SyncMotionBreak | Controls how characters respond to being interrupted from their sync motion | **JCast0** (int): Characters to control<br>**AttrNo0** (int): Jump Type<br>**JAct0** (int): Next Default<br>**JSub0** (int): Next Default<br>**JTrack0** (int): Next Default<br>**JFrame0** (int): Next Default<br>**WeakAct0** (int): Next Default<br>**WeakSub0** (int): Next Default<br>**JCast1** (int): Characters to control<br>**AttrNo1** (int): Jump Type<br>**JAct1** (int): Next Default<br>**JSub1** (int): Next Default<br>**JTrack1** (int): Next Default<br>**JFrame1** (int): Next Default<br>**WeakAct1** (int): Next Default<br>**WeakSub1** (int): Next Default<br>**JCast2** (int): Characters to control<br>**AttrNo2** (int): Jump Type<br>**JAct2** (int): Next Default<br>**JSub2** (int): Next Default<br>**JTrack2** (int): Next Default<br>**JFrame2** (int): Next Default<br>**WeakAct2** (int): Next Default<br>**WeakSub2** (int): Next Default<br>**JCast3** (int): Characters to control<br>**AttrNo3** (int): Jump Type<br>**JAct3** (int): Next Default<br>**JSub3** (int): Next Default<br>**JTrack3** (int): Next Default<br>**JFrame3** (int): Next Default<br>**WeakAct3** (int): Next Default<br>**WeakSub3** (int): Next Default<br>**CDT** (float): Cumulative Displacement Trigger |
| `SyncMotionBreakClearCast` | Clear SyncMotionBreak Cast | Clear cast ID for synced motion |  |
| `SyncMotionBreakEnd` | End SyncMotionBreak | Close window allowing breaking up sync motion |  |
| `SyncMotionBreak_Window` | SyncMotionBreak | Define window in anim where after down blendout can occur |  |

### Invincibility (4)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `DisableInvincibility` | Disable Invincibility | AVOID USE, for backwards compat | **Invincibility Type** (enum): Type of attack invincibility |
| `EndInvincibility` | End Invincibility | End of invincibility window |  |
| `Invincibility_Window` | Invincibility Window | Make character invincible |  |
| `StartInvincibility` | Start Invincibility | Enable invincibility during this window | **Invincibility Type** (enum): Type of attack invincibility |

### Overlays (4)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `StartOverlay` | Start Overlay | Starts an overlay. | **StateName** (stringhash): Name of overlay state to play<br>**FadeInFrames** (int): Fade in frame numbers<br>**AutoLoop** (bool): If true, overlay is automatically restarted  when it reaches its fadeout event<br>**SpeedMultiplier** (float): Speed multiplier to speed up or slow down playback rate<br>**WeightMultiplier** (float): Weight multiplier to influence the overall weight of an animation |
| `StopAllOverlay` | Stop All Overlays | Stops all overlays. | **FadeOutFrames** (int): Fade out frame numbers |
| `StopOverlay` | Stop Overlay | Stops an overlay. | **StateName** (stringhash): Name of overlay state to stop<br>**FadeOutFrames** (int): Fade out frame numbers |
| `StopOverlayLayer` | Stop Overlay Layer | Stops any overlay on the layer. | **LayerName** (stringhash): Name of overlay layer to stop<br>**FadeOutFrames** (int): Fade out frame numbers |

### Cutscene_VFX (3)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `FLASH` | Flash | Camera flashes in the crowd | **Intensity** (int): Intensity of flashes |
| `SWEATCH` | Sweat | Degree of sweat | **Intensity** (int): Sweat Intensity (0-255) |
| `VIB` | Vibration | Controller Vibration | **Vibration Style** (int): Vibration style |

### FBCons (3)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `FBCONS_OFF` | FBCons_Off | Turn off Constraint | **Blend Frames** (int): Number of fade-out frames<br>**Ease In** (bool): Ease blend in<br>**Ease Out** (bool): Ease blend out |
| `FBCONS_ON` | FBCons_On | Turn on Constraint | **Part** (int): Part to attach<br>**Target Part** (int): Target attach part, Not used for 'self' Option types<br>**Target** (int): Target cast, Not used for 'self' Option types.  If Cast set doesn't exist, defaults to current targeted opponent<br>**Translate Rate** (int): Translate Rate, (0-100 weight)<br>**Rotate Rate** (int): Rotate Rate (0-100 weight)<br>**Pull Rate** (int): Pull Rate, if IK can't reach target, will move hips to complete alignment (0-100 weight)<br>**Options** (int): Options - bitfield arg<br>**Blend Frames** (int): Number of fade-in frames<br>**Body Size** (int): Character size matchup<br>**Ease In** (bool): Ease blend in<br>**Ease Out** (bool): Ease blend out |
| `FB_CONS_WINDOW` | FullBody Constraint Window | full body constraint active window |  |

### FBOffset (3)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `FBOFFSET_OFF` | FBOffset_Off | Turn off Offset | **Frames** (int): Number of fadeout frames (60fps)<br>**Ease In** (bool): Ease blend in<br>**Ease Out** (bool): Ease blend out |
| `FBOFFSET_ON` | FBOffset_On | Turn on Offset | **Parts and Target Pack** (int): The body part to offset and which character to use as a reference<br>**Offset X** (float): Flat x-axis offset<br>**Offset Y (Pull Weight for Hips)** (float): For Hips: 0.0 is current scale, 0.0->1.0 is blend amount to standard scale, 0.0->-1.0 is blend amount to target scale<br>**Offset Z** (float): Flat z-axis offset<br>**Frames** (int): Number of fadein frames (60fps)<br>**Body Size** (int): Character size matchup<br>**Self Body Size** (bool): BodySize compares self to authored<br>**Ease In** (bool): Ease blend in<br>**Ease Out** (bool): Ease blend out |
| `FB_OFFSET_WINDOW` | FullBody Offset Window | full body Offset active window |  |

### Place (3)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `SetCageState` | SetCageState |  | **CageState** (int): Character cagestate |
| `SetPlace` | SetPlace | Set what place/location the wrestler is currently in | **Place** (stringhash): Character place |
| `SetPlaceTrenchRing` | SetPlaceTrenchRing | Sets place to Ring if Trench and Trench if Ring |  |

### Promo (3)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `EndPromoEntranceEffects` | End Promo Entrance Effects | End entrance effects (titantrons, music, lights) for this character. |  |
| `PromoEntranceEffects_Window` | Promo Entrance Effects Window | Entrance effects (titantrons, music, lights) for this character |  |
| `StartPromoEntranceEffects` | Start Promo Entrance Effects | Start entrance effects (titantrons, music, lights) for this character. |  |

### Referee (3)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `CanStartNextCount` | Can Start Next Count | Allows the ref to start the next count after this point if input is given |  |
| `CheckDirtyPin` | Check For Dirty Pin | Checks for a Dirty Pin in the given count sequence |  |
| `IncrementCount` | Increment Count | Increments the current Referee Count |  |

### Rope_Attach (3)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `Rope_Attach_Off_Windowed` | Rope_Attach_Off_Windowed | Detach ropes by body part | **Parts** (int): Body Part that the AP is on<br>**Blend Frames** (int): Number of fade-in frames |
| `Rope_Attach_On_Windowed` | Rope_Attach_On_Windowed | Attach rope to character | **Target Rope** (int): Target Rope to attach. 3 for Auto<br>**Parts** (int): Body Part that the AP is on<br>**Attach Point** (int): Attach point on the character<br>**Percent** (float): Attachment strength, Decimal value not a Percent, should be set between 0.0 and 1.0<br>**Blend Frames** (int): Number of fade-in frames |
| `Rope_Attach_Window` | Rope_Attach_Window | Windowed version of rope_attach on/off events |  |

### Vehicle (3)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `VehiclePositionAdjustment` | Vehicle Position Adjustment | Adjust the position of the vehicle | **Vehicle Position Rate** (float): position adjustment<br>**Char Position Rate** (float): position adjustment<br>**Target Position Rate** (float): position adjustment |
| `VehicleRemoveController` | Vehicle Remove Controller | Remove the controller character from the vehicle | **Style** (enum): Release vehicle style |
| `VehicleRemoveRider` | Vehicle Remove Rider | Remove the rider character from the vehicle |  |

### Face (2)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `PlayFace` | Play Face | Play facial overlay state | **Expression** (stringhash): Facial expression to play<br>**Fadein Frames** (int): Number of fadein frames<br>**Custom Animation** (stringhash): State name used for Custom Expression option<br>**Overlay override** (stringhash): Overlay Override for face animation |
| `StopFace` | Stop Face | Stop current face overlay | **Layer** (stringhash): Layer name to stop<br>**Fadeout Frames** (int): Number of fadeout frames |

### Hidden (2)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `FadeIn` | FadeIn | IT SHOULD BE NEVER PLACED INTO A STATE NODE, THIS EVENT IS RUNTIME GENERATED |  |
| `FadeOut` | FadeOut | IT SHOULD BE NEVER PLACED INTO A STATE NODE, THIS EVENT IS RUNTIME GENERATED |  |

### Parts (2)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `Parts` | Parts | Play hand or face animation | **Body part** (enum): Body part to play pose/anim on<br>**Pose** (int): Pose/animation to play<br>**Blend Frames** (int): Number of fade-in frames |
| `StopParts` | Stop Parts | Turn off parts overlays | **Body Part** (enum): Which part(s) to turn off<br>**Fadeout Frames** (int): Number of fade-out frames |

### Rope_Anim (2)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `rope_start` | Rope start | Start playing rope animation on rope | **Blend Frames** (int): Number of Frames to blend from physics position to animated position |
| `rope_stop` | Rope stop | Stop playing rope animation on rope |  |

### Yks_GameFlag (2)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `Da2` | DA2 | UNKNOWN | **UNKNOWN** (int): UNKNOWN |
| `SyncPos` | SyncPos | Align to another character | **A X** (bool): Use Char A x-coordinate position<br>**B X** (bool): Use Char B x-coordinate position<br>**C X** (bool): Use Char C x-coordinate position<br>**D X** (bool): Use Char D x-coordinate position<br>**A Y** (bool): Use Char A y-coordinate position<br>**B Y** (bool): Use Char B y-coordinate position<br>**C Y** (bool): Use Char C y-coordinate position<br>**D Y** (bool): Use Char D y-coordinate position<br>**A Z** (bool): Use Char A z-coordinate position<br>**B Z** (bool): Use Char B z-coordinate position<br>**C Z** (bool): Use Char C z-coordinate position<br>**D Z** (bool): Use Char D z-coordinate position<br>**Angle** (int): Angle to turn<br>**Rotation** (enum): Character to orient rotation around<br>**Use Root** (bool): Use the transform of the characters when they began playing there animation in instead of their current transform<br>**Use Center A** (bool): Appears to use character A as starting direction even if not center of orientation<br>**Use Weapon A** (bool): Use the center of weapon A<br>**Use Weapon B** (bool): Use the center of weapon B |

### History (1)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `HistoryEvent` | History Event | Trigger a history event | **Event** (stringhash): History event to Trigger |

### Pose (1)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `SetPose` | SetPose | Set what pose the wrestler is currently in | **Pose** (stringhash): Character pose<br>**MirroredPose** (bool): Is this the mirrored version of the selected pose |

### Step_1 (1)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `Step1` | Step1 | Generic events level 1 | **Type** (int): Step Type<br>**Value** (int): Value<br>**Value2** (int): (optional) second Value |

### Step_2 (1)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `Step2` | Step2 | Generic events level 2 | **Type** (int): Step Type<br>**Value** (int): Value<br>**Value2** (int): (optional) second Value |

### Step_3 (1)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `Step3` | Step3 | Generic events level 3 | **Type** (int): Step Type<br>**Value** (int): Value<br>**Value2** (int): (optional) second Value |

### Step_4 (1)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `Step4` | Step4 | Generic events level 4 | **Type** (int): Step Type<br>**Value** (int): Value<br>**Value2** (int): (optional) second Value |

### Step_5 (1)

| Event | Name in game | Description | Arguments |
|---|---|---|---|
| `Step5` | Step5 | Generic events level 5 | **Type** (int): Step Type<br>**Value** (int): Value<br>**Value2** (int): (optional) second Value |
